# Data Protection Standard (DP-003)

## 1. Personal data
Email addresses, phone numbers, government identifiers such as Aadhaar and PAN, and payment card numbers are personal or sensitive data. They must not be sent to external AI services or written to logs in clear text.

## 2. AI assistants
AI assistants must redact personal data before calling a language model. AI assistants may recommend but must never execute a privileged change without a recorded human approval, except for the automatic approvals defined in PAM-001 section 6.

## 3. Audit retention
Audit records of access decisions are retained for 7 years and must include the requester, approver, tool called, arguments and decision.
