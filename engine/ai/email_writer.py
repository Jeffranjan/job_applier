"""
engine/ai/email_writer.py
AI-written cold emails: prompts driven by the active candidate profile, safety and spam checks on what comes
back, and the template fallback (email_templates.py) when no provider answers or a draft fails a check.
"""

import re

from engine.ai.email_templates import (
    ai_guidance,
    ensure_experience_note,
    experience_stretch_guidance,
    fallback_email_body,
    fallback_subject,
)
from engine.ai.guardrails import UNTRUSTED_NOTE, fence, neutralize, output_problems
from engine.ai.router import generate_with_provider, model_name
from engine.ai.spam_check import SPAM_WORDS, check_spam_score, clean_email_body, clean_subject
from engine.core.config import Config
from engine.core.log import get_logger

log = get_logger(__name__)

FIT_RULES = """- Open with one specific responsibility, requirement, or product from the post, in your own words.
- Connect that detail to the strongest supplied project or achievement. Explain what the candidate built and why it is relevant.
- If no project fits, use one or two supplied skills that actually match the post. Do not list the whole stack.
- Use the actual advertised role, even if it differs from the candidate's preferred title. Omit the company if the
  listing metadata is only a headline or if the post does not clearly tie the company to this opening.
- Treat overall and relevant experience as separate profile facts. Use at most one duration when it helps.
  Never attribute the full duration to an individual skill or project.
- Do not claim a missing requirement, infer results from a tool name, or invent responsibilities, metrics, or connections.
- If the post is sparse, keep the email brief and use the role and a confirmed skill that fits."""


# Email body prompt: domain-agnostic, driven by the active candidate profile
BODY_PROMPT = """You are {name}, a {role} with {experience} of experience.
{education_line}{value_prop_line}{projects_line}{track_line}Your core skills and competencies: {skills}
Relevant experience reported by candidate: {relevant_experience}
Listing metadata:
{company}

A recruiter or hiring manager posted this opportunity on {source}:
{post_text}

{untrusted_note}

Write a polished, concise, and professional job application email directly to this recruiter.

Follow this structure:
1. GREETING:
   - Start with "Hi there,". Use a name only when the recipient's identity has been supplied separately.

2. OPENING & HOOK:
   - Start with a concrete responsibility, product, or problem from the listing, or a confirmed skill that relates to it.
   - Avoid generic openings such as "I am writing to apply," "I'd like to express my interest," and "I came across your post."
   - If the listing is sparse, use the role title and the most relevant confirmed skill.

3. VALUE PROPOSITION & RELEVANT FIT:
{fit_rules}

4. ALIGNMENT & CALL TO ACTION:
   - Express enthusiasm to contribute to their team's goals and mention that your updated resume is attached for their review.

CRITICAL GUIDELINES:
- Tone: Confident, practical, articulate, and respectful.
- DO NOT invent tools, degrees, or experience not present in your profile.
- DO NOT use gimmicky spam buzzwords like: {spam_words}
- DO NOT write sign-offs like "Best regards" or contact details at the end (the system appends your verified signature automatically).
- Output ONLY the clean email body text without headers, subject, or quotes.

Write the email now:"""


# Subject line prompt
SUBJECT_PROMPT = """You are an expert recruiter and career coach.
Write ONE modern, polished email subject line for an application to this job post.

Job Post Details:
{post_text_short}

{untrusted_note}

Applicant Profile:
- Full Name: {name}
- Target Role: {role}
- Experience: {experience}
- Core Skills: {skills}
- Target Company: {company}

DESIGN INSTRUCTIONS:
- Make the role easy to recognize. Include one relevant skill, hiring priority, or company name when it adds useful context.
- Use the advertised title and the post's language. Omit details you cannot verify from the supplied information.
- Length: 6 to 11 words. (Under 80 characters).
- FORBIDDEN: NO spam buzzwords ("Urgent", "Excited", "Hire me", "Greetings"), NO exclamation marks, NO all-caps words except domain acronyms.
- Output ONLY the final subject line text. NO quotation marks. NO explanation.

Subject Line:"""


COMBINED_PROMPT = """You are {name}, a {role} with {experience} of experience.
{education_line}{value_prop_line}{projects_line}{track_line}Your core skills and competencies: {skills}
Relevant experience reported by candidate: {relevant_experience}
Listing metadata:
{company}
{greeting_instruction}

A recruiter or hiring manager posted this opportunity on {source}:
{post_text}

{untrusted_note}

Write BOTH a polished subject line AND a concise, professional job application email body in ONE response.

SUBJECT RULES:
- 6 to 11 words, under 80 characters, NO quotation marks, NO exclamation marks.
- Use the advertised title. Include a relevant skill or confirmed company name when it adds useful context.

BODY RULES:
{fit_rules}
- Keep it to 2 or 3 short paragraphs. Avoid stock openings and generic praise.
- Close with a simple invitation to talk and mention the attached resume.
- Omit spam words ({spam_words}), URLs, exclamation marks, and sign-offs. The system appends the signature.

FORMAT YOUR OUTPUT EXACTLY AS:
SUBJECT: <subject line here>
---BODY---
<email body here>"""


def _profile_prompt_context(post_text: str = "") -> dict[str, str]:
    edu = f"Education: {Config.YOUR_EDUCATION}\n" if Config.YOUR_EDUCATION else ""
    vp = f"Career Highlights: {Config.YOUR_VALUE_PROPOSITION}\n" if Config.YOUR_VALUE_PROPOSITION else ""
    if Config.active_notice_period():
        vp += (
            f"Availability: {Config.active_notice_period()}. State this clearly in ONE short sentence in the "
            "closing paragraph (e.g. \"I am an immediate joiner and can start right away.\"). "
            "If the subject stays under 80 characters, you may end it with \"| Immediate Joiner\".\n"
        )
    exp_note = experience_stretch_guidance(post_text)
    if exp_note:
        vp += exp_note + "\n"

    track_line = ai_guidance(post_text)       # your own tone guide from profiles/<name>/email_templates.json
    projects = [part.strip() for part in re.split(r"[;\n]", Config.YOUR_PROJECTS or "") if part.strip()]
    project_lines = "\n".join(f"- {project[:300]}" for project in projects[:6])

    return {
        "education_line": edu,
        "value_prop_line": vp,
        "projects_line": f"Candidate projects:\n{project_lines}\n" if project_lines else "",
        "track_line": track_line,
        "relevant_experience": Config.RELEVANT_EXPERIENCE or Config.YOUR_EXPERIENCE,
        "fit_rules": FIT_RULES,
    }


def _body_is_safe(body: str, provider: str = "ai") -> bool:
    """Guardrails on an AI email body: no secrets, placeholders, AI self-talk, injected text, links/emails/phones."""
    problems = output_problems(body, min_words=25, max_words=400)
    if problems:
        log.info(f"[{(provider or 'ai').upper()}] 🛡️  Guardrail rejected AI body ({'; '.join(problems)}) — using fallback template")
        return False
    return True


def _subject_is_safe(subject: str, provider: str = "ai") -> bool:
    problems = output_problems(subject, min_words=2, max_words=16)
    if "\n" in subject or "\r" in subject:
        problems.append("multi-line subject")
    if problems:
        log.info(f"[{(provider or 'ai').upper()}] 🛡️  Guardrail rejected AI subject ({'; '.join(problems)}) — using fallback subject")
        return False
    return True


def _named_greeting(name: str) -> str:
    clean_name = neutralize(name, 80)
    parts = clean_name.split()
    if not parts or len(parts) > 5:
        return ""
    if any(not part.replace("-", "").replace("'", "").replace("’", "").isalpha() for part in parts):
        return ""
    if parts[0].casefold() in {"careers", "hiring", "hr", "linkedin", "recruiter", "recruitment", "talent", "unknown"}:
        return ""
    if output_problems(clean_name):
        return ""
    return f"Hi {parts[0]},"


def _with_greeting(body: str, greeting: str) -> str:
    if not greeting:
        return body
    body = re.sub(r"\A(?:hi|hello|dear)\b[^\n]*[,!]\s*(?:\n|$)", "", body, count=1, flags=re.IGNORECASE)
    return f"{greeting}\n\n{body.lstrip()}"


def generate_email_body(post_text: str, company: str = "", source: str = "LinkedIn") -> str:
    """
    Generate a spam-safe, human-like email body using primary AI (and fallback AI).
    Falls back to clean profile template if all providers fail or flag spam.
    """
    ctx = _profile_prompt_context(post_text)
    prompt = BODY_PROMPT.format(
        name=Config.YOUR_NAME,
        role=Config.YOUR_ROLE,
        experience=Config.YOUR_EXPERIENCE,
        skills=Config.YOUR_SKILLS or Config.YOUR_ROLE,
        company=fence("listing_metadata", company, 120),
        post_text=fence("job_post", post_text, 2400),
        untrusted_note=UNTRUSTED_NOTE,
        source=source or "a job board",
        spam_words=", ".join(SPAM_WORDS[:12]),
        **ctx,
    )

    body, used_provider = generate_with_provider(prompt, max_tokens=500, temperature=0.75, purpose="email",
                                         label=f"Email body for {company or 'this job'} ({source})")
    provider_label = model_name(used_provider)

    if not body:
        log.info(f"[{used_provider.upper()}] ⚠️  No response from model — using fallback template")
        return fallback_email_body(post_text)

    body = clean_email_body(body)
    if not _body_is_safe(body, used_provider):
        return fallback_email_body(post_text)

    spam = check_spam_score(body)
    if spam["score"] > 0:
        log.info(f"[{used_provider.upper()}] Spam score: {spam['score']} | Issues: {spam}")
        if spam["triggered_spam_words"] or spam["score"] >= 4:
            log.info(f"[{used_provider.upper()}] ⚠️  Generated body flagged spam check — using fallback template")
            return fallback_email_body(post_text)
    else:
        log.info(f"[{used_provider.upper()}] Email is spam-clean (score: 0)")

    body = ensure_experience_note(body, post_text)
    log.info(f"[{used_provider.upper()}] Email generated ({len(body.split())} words) via {provider_label}")
    return body


def generate_subject_line(post_text: str, company: str = "") -> str:
    """
    Generate a modern, high-converting subject line using primary AI (and fallback AI).
    Falls back to polished DevOps template if unavailable.
    """
    prompt = SUBJECT_PROMPT.format(
        post_text_short=fence("job_post", post_text, 500),
        untrusted_note=UNTRUSTED_NOTE,
        name=Config.YOUR_NAME,
        role=Config.YOUR_ROLE,
        experience=Config.YOUR_EXPERIENCE,
        skills=Config.YOUR_SKILLS,
        company=fence("listing_metadata", company, 120),
    )

    subject, used_provider = generate_with_provider(prompt, max_tokens=60, temperature=0.6, purpose="email",
                                            label=f"Subject line for {company or 'this job'}")

    if not subject:
        return fallback_subject(company, post_text)

    subject = clean_subject(subject)

    if not subject or len(subject) > 85 or len(subject) < 8:
        log.info(f"[{used_provider.upper()}] Subject length {len(subject)} out of range — using fallback subject")
        return fallback_subject(company, post_text)

    spam = check_spam_score(subject)
    if spam["score"] > 0:
        log.info(f"[{used_provider.upper()}] Subject spam score {spam['score']} — using fallback subject")
        return fallback_subject(company, post_text)
    if not _subject_is_safe(subject, used_provider):
        return fallback_subject(company, post_text)

    log.info(f"[{used_provider.upper()}] Subject: '{subject}'")
    return subject


def generate_email_content(
    post_text: str, company: str = "", source: str = "LinkedIn", *, recruiter_name: str = "",
) -> tuple[str, str]:
    """
    Generate BOTH subject line and email body in a single LLM request.
    Tries primary provider first, then AI_FALLBACK_PROVIDER (e.g. Gemini), then DevOps templates.
    Returns: (subject, body)
    """
    ctx = _profile_prompt_context(post_text)
    greeting = _named_greeting(recruiter_name)
    greeting_instruction = (
        f"Start the body with this exact line: {greeting}" if greeting else
        'Greet a recruiter by first name only if the post clearly names them as the contact. Otherwise use "Hi there,".'
    )
    prompt = COMBINED_PROMPT.format(
        name=Config.YOUR_NAME,
        role=Config.YOUR_ROLE,
        experience=Config.YOUR_EXPERIENCE,
        skills=Config.YOUR_SKILLS or Config.YOUR_ROLE,
        company=fence("listing_metadata", company, 120),
        greeting_instruction=greeting_instruction,
        post_text=fence("job_post", post_text, 2400),
        untrusted_note=UNTRUSTED_NOTE,
        source=source or "a job board",
        spam_words=", ".join(SPAM_WORDS[:12]),
        **ctx,
    )

    raw, used_provider = generate_with_provider(prompt, max_tokens=600, temperature=0.7, purpose="email",
                                        label=f"Email (subject + body) for {company or 'this job'} ({source})")
    provider_label = model_name(used_provider)

    if not raw:
        log.warning("[AI] ⚠️  All AI providers unavailable — using profile fallback template")
        return fallback_subject(company, post_text), _with_greeting(fallback_email_body(post_text), greeting)

    subject_raw = ""
    body_raw = ""
    parts = re.split(
        r"\n\s*(?:\*{0,2})(?:---\s*BODY\s*---|BODY:)\s*(?:\*{0,2})(?:\n|$)",
        raw,
        maxsplit=1,
        flags=re.IGNORECASE,
    )
    if len(parts) == 2:
        head, body_raw = parts
        m = re.search(r"(?:\*{0,2})SUBJECT(?:\*{0,2})\s*:\s*(.+)", head, re.IGNORECASE)
        subject_raw = m.group(1).strip() if m else head.strip()
    else:
        lines = [ln.strip() for ln in raw.strip().splitlines()]
        if lines and re.match(r"^(?:\*{0,2})SUBJECT(?:\*{0,2})\s*:", lines[0], re.IGNORECASE):
            subject_raw = re.sub(r"^(?:\*{0,2})SUBJECT(?:\*{0,2})\s*:\s*", "", lines[0], flags=re.IGNORECASE)
            body_raw = "\n".join(lines[1:]).strip()
        else:
            body_raw = raw.strip()

    # Validate & sanitize subject
    subject = clean_subject(subject_raw) if subject_raw else ""
    if (not subject or len(subject) > 85 or len(subject) < 8 or check_spam_score(subject)["score"] > 0
            or not _subject_is_safe(subject, used_provider)):
        subject = fallback_subject(company, post_text)

    # Validate & sanitize body
    body = clean_email_body(body_raw) if body_raw else ""
    if not body or len(body) < 40 or not _body_is_safe(body, used_provider):
        body = fallback_email_body(post_text)
    else:
        spam = check_spam_score(body)
        if spam["triggered_spam_words"] or spam["score"] >= 4:
            log.info(f"[{used_provider.upper()}] ⚠️  Generated body flagged spam check — using DevOps fallback template")
            body = fallback_email_body(post_text)

    body = ensure_experience_note(body, post_text)
    log.info(f"[{used_provider.upper()}] Drafted ({len(body.split())} words) via {provider_label} | Subject: '{subject}'")
    return subject, _with_greeting(body, greeting)
