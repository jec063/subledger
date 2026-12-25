-- No actor identifiers, resource contents, login identifiers or contact details.
SELECT (created_at AT TIME ZONE 'UTC')::date AS event_day, action,
 count(*) AS events
FROM audit_events
WHERE organization_id=:org AND (created_at AT TIME ZONE 'UTC')::date
 BETWEEN CAST(:day AS date)-29 AND CAST(:day AS date)
 AND resource_type IN ('subscription','assignment','employee')
GROUP BY 1,2 ORDER BY 1,2
