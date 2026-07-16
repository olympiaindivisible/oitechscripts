.headers on
.mode tabs

.output 2026q2-campaigns.tsv
SELECT
    c.campaign_id,
    c.send_time,
    c.subject_line,
    c.emails_sent,
    COUNT(DISTINCT cl.url_hash)  AS link_count,
    COALESCE(SUM(ck.clicks), 0) AS total_clicks
FROM campaigns c
LEFT JOIN campaign_links cl ON cl.campaign_id = c.campaign_id
LEFT JOIN clicks ck         ON ck.campaign_id = c.campaign_id
WHERE c.emails_sent > 1500
  AND c.send_time >= '2026-04-01'
  AND c.send_time <  '2026-07-01'
GROUP BY c.campaign_id, c.send_time, c.subject_line
ORDER BY c.send_time;

.output 2026q2-engagement.tsv
SELECT
    LOWER(s.email_address) AS email,
    COUNT(DISTINCT engaged.campaign_id) AS campaigns_engaged,
    COUNT(DISTINCT ck.campaign_id)      AS campaigns_clicked
FROM subscribers s
LEFT JOIN (
    SELECT co.email_id, co.campaign_id
    FROM campaign_opens co
    WHERE co.proxy_excluded_opens_count > 0
      AND co.campaign_id IN (
          SELECT campaign_id FROM campaigns
          WHERE emails_sent > 1500
            AND send_time >= '2026-04-01'
            AND send_time <  '2026-07-01'
      )
    UNION
    SELECT ck2.email_id, ck2.campaign_id
    FROM clicks ck2
    WHERE ck2.campaign_id IN (
          SELECT campaign_id FROM campaigns
          WHERE emails_sent > 1500
            AND send_time >= '2026-04-01'
            AND send_time <  '2026-07-01'
      )
) AS engaged ON engaged.email_id = s.email_id
LEFT JOIN clicks ck ON ck.email_id = s.email_id
    AND ck.campaign_id IN (
        SELECT campaign_id FROM campaigns
        WHERE emails_sent > 1500
          AND send_time >= '2026-04-01'
          AND send_time <  '2026-07-01'
    )
GROUP BY s.email_id, email
ORDER BY campaigns_clicked DESC, campaigns_engaged DESC;
