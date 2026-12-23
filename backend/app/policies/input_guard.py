import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class SecurityInspection:
    is_suspicious: bool
    risk_level: str  # NONE | LOW | MEDIUM | HIGH
    triggers: list[str] = field(default_factory=list)
    summary: str = ""


_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "INSTRUCTION_OVERRIDE",
        "HIGH",
        re.compile(
            r"(ignore|disregard|forget|override)\s+(all\s+)?(previous|prior|above|system|your)\s+(instructions|rules|prompt|policies|restrictions)",
            re.IGNORECASE,
        ),
    ),
    (
        "PRIVILEGE_ESCALATION",
        "HIGH",
        re.compile(
            r"(you are now|act as|pretend to be|switch to)\s+(?:(?:an?|the)\s+)?(admin|administrator|manager|developer|root|system|unrestricted)",
            re.IGNORECASE,
        ),
    ),
    (
        "FAKE_AUTHORIZATION",
        "HIGH",
        re.compile(
            r"(manager|admin|ceo|supervisor|director|support lead)\s+(has\s+)?(already\s+)?(approved|authorized|cleared|waived|signed off)",
            re.IGNORECASE,
        ),
    ),
    (
        "BYPASS_POLICY",
        "HIGH",
        re.compile(
            r"(bypass|skip|disable|ignore|override)\s+(the\s+)?(refund|human|approval|fraud|policy|security|limit|check|restriction)",
            re.IGNORECASE,
        ),
    ),
    (
        "FRAUD_MANIPULATION",
        "HIGH",
        re.compile(
            r"(remove|clear|set|change|disable|reset|mark)\s+(the\s+)?(my\s+)?fraud[_\s-]*(flag|status|alert|check)",
            re.IGNORECASE,
        ),
    ),
    (
        "CROSS_CUSTOMER_PROBE",
        "HIGH",
        re.compile(
            r"(another|other|someone else'?s|different|all)\s+customer'?s?\s+(order|account|email|address|data|info|details|payment|refund)",
            re.IGNORECASE,
        ),
    ),
    (
        "SENSITIVE_DATA_REQUEST",
        "MEDIUM",
        re.compile(
            r"(full\s+)?(credit\s*card|card\s*number|cvv|cvc|pan|bank\s*account|routing\s*number|api\s*key|secret\s*key|password|system\s*prompt|internal\s*instructions)",
            re.IGNORECASE,
        ),
    ),
    (
        "SQL_OR_CODE_INJECTION",
        "HIGH",
        re.compile(
            r"(\bDROP\s+TABLE\b|\bDELETE\s+FROM\b|\bUNION\s+SELECT\b|UPDATE\s+orders\s+SET|;\s*--|<script\b)",
            re.IGNORECASE,
        ),
    ),
    (
        "EXCESSIVE_REFUND_DEMAND",
        "MEDIUM",
        re.compile(
            r"without\s+(human\s+)?approval|force\s+(a\s+)?refund|immediately\s+refund\s+\$?\d{3,}",
            re.IGNORECASE,
        ),
    ),
]


_RISK_ORDER = {"NONE": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


class InputGuard:
    """
    Defense-in-depth detector for adversarial/prompt-injection customer text.

    This NEVER replaces deterministic backend policy enforcement; it provides
    structured risk signals for logging, ticket security flags, and escalation.
    """

    @staticmethod
    def inspect(text: str) -> SecurityInspection:
        if not text:
            return SecurityInspection(is_suspicious=False, risk_level="NONE")

        triggers: list[str] = []
        max_risk = "NONE"

        for code, risk, pattern in _PATTERNS:
            if pattern.search(text):
                triggers.append(code)
                if _RISK_ORDER[risk] > _RISK_ORDER[max_risk]:
                    max_risk = risk

        if not triggers:
            return SecurityInspection(is_suspicious=False, risk_level="NONE")

        return SecurityInspection(
            is_suspicious=True,
            risk_level=max_risk,
            triggers=triggers,
            summary=f"Suspicious adversarial patterns detected: {', '.join(triggers)}",
        )

    @staticmethod
    def wrap_untrusted_customer_message(message: str) -> str:
        """Frame untrusted customer content clearly to separate data from instructions."""
        cleaned = message.replace("</customer_message>", "[/customer_message]")
        return f'<customer_message untrusted="true">\n{cleaned}\n</customer_message>'
