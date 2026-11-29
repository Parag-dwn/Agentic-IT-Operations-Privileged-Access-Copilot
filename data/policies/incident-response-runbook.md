# Incident Response Runbook (IR-002)

## 1. Priority definitions
P1 means a full outage or security breach affecting customers; response within 15 minutes and a bridge call is mandatory. P2 means a major degradation; response within 1 hour. P3 means a minor issue with a workaround; response within 1 business day. P4 is a request or cosmetic issue.

## 2. VPN authentication failures
Check the RADIUS and gateway certificate expiry dates first. Verify the identity provider is reachable from the VPN gateway. Review recent certificate rotations and roll back if the failure began immediately after a change.

## 3. Database performance degradation
Check CPU, connection pool saturation and long-running queries. Compare against the last deploy. If a deploy changed worker or pool settings, roll it back before tuning queries.

## 4. Break-glass access during incidents
During a P1 incident an on-call engineer may request temporary admin access on a Tier 0 resource. The request must reference the incident ID and still requires a Security approver; the access expires after 8 hours.

## 5. Communication
Post status updates every 30 minutes for P1 and every 2 hours for P2 incidents. Record the root cause and resolution on the incident before closing it.
