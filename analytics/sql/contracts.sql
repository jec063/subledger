-- An assignment contributes at most once, before joining any dimensions.
WITH capacity AS (
 SELECT subscription_id,
 count(*) FILTER (WHERE assigned_on <= :day AND (revoked_on IS NULL OR revoked_on > :day)) AS held,
 count(*) FILTER (WHERE assigned_on > :day AND (revoked_on IS NULL OR revoked_on > assigned_on)) AS reserved
 FROM assignments WHERE organization_id = :org GROUP BY subscription_id
)
SELECT s.*, v.name AS vendor, d.name AS department, p.name AS plan,
 coalesce(a.held,0) AS held, coalesce(a.reserved,0) AS reserved
FROM subscriptions s
LEFT JOIN capacity a ON a.subscription_id=s.id
LEFT JOIN vendors v ON v.id=s.vendor_id AND v.organization_id=s.organization_id
LEFT JOIN departments d ON d.id=s.department_id AND d.organization_id=s.organization_id
LEFT JOIN plans p ON p.id=s.plan_id AND p.vendor_id=s.vendor_id AND p.organization_id=s.organization_id
WHERE s.organization_id=:org ORDER BY s.id
