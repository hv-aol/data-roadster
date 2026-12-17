SELECT
    desk_id,
    COALESCE(desk_name, 'Desk ' || desk_id::text) AS desk_name,
    COUNT(DISTINCT global_event_id) AS events_count,
    COALESCE(SUM(total_registered_participants), 0) AS total_registrations,
    COALESCE(SUM(new_participants_count), 0) AS new_participants,
    COALESCE(SUM(repeat_participants_count), 0) AS repeat_participants
FROM v_llm_secure_event_summary
WHERE COALESCE(event_status, 'Not Cancelled') != 'Cancelled'
  AND event_start_date >= (CURRENT_DATE - INTERVAL '3 months')
  AND event_start_date <= CURRENT_DATE
GROUP BY desk_id, COALESCE(desk_name, 'Desk ' || desk_id::text)
ORDER BY total_registrations DESC
