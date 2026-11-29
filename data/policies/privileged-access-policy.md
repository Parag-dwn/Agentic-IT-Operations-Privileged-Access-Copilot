# Privileged Access Management Policy (PAM-001)

## 1. Scope
This policy applies to every request for elevated, administrative or production access to company systems, databases, cloud accounts and Kubernetes clusters.

## 2. Resource sensitivity tiers
Tier 0 resources are production-db, payments-api, iam-admin and prod-k8s. Tier 1 resources are finance-db, hr-db and staging-k8s. Tier 2 resources are it-support, wiki and test environments.
Any write, admin or owner role on a Tier 0 resource is high risk and always requires approval from the Security team.

## 3. Least privilege
Read-only access must be requested before write access. A request for an admin or owner role must state a business justification of at least one sentence and a ticket or incident reference.

## 4. Department alignment
Access to finance-db is limited to the Finance department. Access to hr-db is limited to the HR department. A request from outside the owning department is medium risk at minimum and requires Security approval.

## 5. Segregation of duties
A user may never approve their own access request. A user holding a developer role on a system may not also hold an approver or security-admin role on the production equivalent of that system.

## 6. Automatic approval
Read-only access to a Tier 2 resource, requested by an active user with a justification, may be approved automatically. Every automatic approval is recorded in the audit log.

## 7. Time-bound access
Admin access on Tier 0 resources is granted for a maximum of 8 hours and must be revoked when the linked incident is resolved.
