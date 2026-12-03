SELECT
    SUBSTR(event_start_month::text, 1, 7) AS month,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
WHERE event_start_month IS NOT NULL
  AND COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
  AND event_start_date >= (CURRENT_DATE - INTERVAL '1 year')
GROUP BY 1
ORDER BY 1 ASC
