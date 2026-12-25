SELECT currency, count(*) AS contracts,
 count(*) FILTER (WHERE start_date<=:day AND (end_date IS NULL OR end_date>:day)
 AND (cancellation_effective_date IS NULL OR cancellation_effective_date>:day)) AS active
FROM subscriptions WHERE organization_id=:org GROUP BY currency ORDER BY currency
