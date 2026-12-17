SELECT
    COALESCE(apex_name, 'Unassigned Apex') AS apex_name,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations
FROM v_llm_secure_event_summary
WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
  AND event_start_date >= (CURRENT_DATE - INTERVAL '3 months')
  AND event_start_date <= CURRENT_DATE
GROUP BY 1
ORDER BY total_registrations DESC
