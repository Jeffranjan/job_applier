"""
engine/mail/email_verifier.py
Pre-send email validation and verification:
1. Syntax validation (RFC 5322)
2. Disposable / temporary email filter
3. Spam-trap / system email filter
4. Known mail providers and layered DNS checks
"""

import re
import socket

import dns.exception
import dns.resolver

# Standard strict email regex — local part starts & ends with letter/digit (1+ chars)
EMAIL_REGEX = re.compile(
    r'^[a-zA-Z0-9](?:[a-zA-Z0-9_.+-]*[a-zA-Z0-9])?@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
)

# Disposable email providers / domains to avoid
DISPOSABLE_DOMAINS = {
    "mailinator.com", "tempmail.com", "10minutemail.com", "guerrillamail.com",
    "sharklasers.com", "throwawaymail.com", "getairmail.com", "yopmail.com",
    "trashmail.com", "maildrop.cc", "dispostable.com", "temp-mail.org",
    "example.com", "test.com", "sample.com", "domain.com", "fake.com"
}

# Free/personal email domains (skipped when SKIP_PERSONAL_EMAILS=true)
PERSONAL_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.in",
    "hotmail.com", "outlook.com", "live.com", "msn.com", "icloud.com",
    "me.com", "aol.com", "protonmail.com", "proton.me", "rediffmail.com",
    "gmx.com", "yandex.com", "zohomail.in",
}

MAJOR_TRUSTED_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "yahoo.co.uk",
    "hotmail.com", "outlook.com", "live.com", "msn.com", "icloud.com",
    "me.com", "mac.com", "proton.me", "protonmail.com", "zoho.com", "zoho.in",
    "aol.com", "yandex.com", "mail.com", "gmx.com",
}
DNS_TEMPORARY_FAILURE = "DNS verification temporarily unavailable"

_PUBLIC_RESOLVER = dns.resolver.Resolver(configure=False)
_PUBLIC_RESOLVER.nameservers = ["8.8.8.8", "1.1.1.1", "8.8.4.4", "1.0.0.1"]
_PUBLIC_RESOLVER.timeout = 2.5

# Spam trap / system accounts to avoid
SYSTEM_USERNAMES = {
    "abuse", "postmaster", "spam", "webmaster", "security",
    "hostmaster", "root", "ftp", "mailer-daemon"
}

# In-memory cache for verified domains so we don't query DNS repeatedly
_DOMAIN_MX_CACHE: dict[str, bool] = {}


def is_personal_email(email: str) -> bool:
    """Return True if the email uses a free/personal webmail domain."""
    clean_email = email.strip().lower()
    if "@" not in clean_email:
        return False
    domain_part = clean_email.split("@", 1)[1]
    return domain_part in PERSONAL_DOMAINS


def check_syntax(email: str) -> bool:
    """Validate email format and length"""
    if not email or len(email) > 254:
        return False
    if not EMAIL_REGEX.match(email):
        return False
    # Check consecutive dots
    return ".." not in email


def _resolve(domain: str, record_type: str):
    """Try system DNS, then public DNS when the first resolver is unavailable."""
    for resolve, lifetime in ((dns.resolver.resolve, 4.0), (_PUBLIC_RESOLVER.resolve, 5.0)):
        try:
            return resolve(domain, record_type, lifetime=lifetime)
        except dns.resolver.NoAnswer:
            return ()
        except dns.resolver.NXDOMAIN:
            raise
        except (dns.exception.DNSException, OSError):
            continue
    return None


def _implicit_mx(domain: str) -> bool | None:
    """Check for an address record after DNS confirms there is no MX record."""
    ipv4 = _resolve(domain, "A")
    if ipv4:
        return True
    ipv6 = _resolve(domain, "AAAA")
    if ipv6:
        return True
    if ipv4 is not None and ipv6 is not None:
        return False
    try:
        if socket.getaddrinfo(domain, None, type=socket.SOCK_STREAM):
            return True
    except OSError:
        pass
    return None


def _domain_mail_status(domain: str) -> bool | None:
    if domain in MAJOR_TRUSTED_DOMAINS:
        return True
    if domain in _DOMAIN_MX_CACHE:
        return _DOMAIN_MX_CACHE[domain]
    try:
        mx = _resolve(domain, "MX")
        if mx is None:
            return None
        status = any(str(getattr(record, "exchange", "")).strip() not in ("", ".") for record in mx) if mx else _implicit_mx(domain)
    except dns.resolver.NXDOMAIN:
        status = False
    if status is not None:
        _DOMAIN_MX_CACHE[domain] = status
    return status


def check_domain_mx(domain: str) -> bool:
    """Return whether the domain has a usable explicit or implicit MX."""
    return _domain_mail_status(domain.lower().strip()) is True


def verify_email(email: str) -> tuple[bool, str]:
    """
    Full verification suite for a recipient email address.
    Returns (is_valid: bool, reason: str)
    """
    clean_email = email.strip().lower()

    # 1. Syntax check
    if not check_syntax(clean_email):
        return False, "Invalid email syntax"

    try:
        user_part, domain_part = clean_email.split("@", 1)
    except ValueError:
        return False, "Missing @ or invalid structure"

    # 2. System / Spam trap username check
    if user_part in SYSTEM_USERNAMES:
        return False, f"System/Trap username: {user_part}"

    # 3. Disposable domain check
    if domain_part in DISPOSABLE_DOMAINS:
        return False, f"Disposable or test domain: {domain_part}"

    # 4. Top-level domain (TLD) length
    tld = domain_part.split(".")[-1]
    if len(tld) < 2:
        return False, f"Invalid TLD: .{tld}"

    # 5. Live DNS MX Record check
    has_mx = _domain_mail_status(domain_part)
    if has_mx is None:
        return False, DNS_TEMPORARY_FAILURE
    if not has_mx:
        return False, f"Domain '{domain_part}' has no mail exchanger"

    return True, "Email syntax and mail domain verified"
