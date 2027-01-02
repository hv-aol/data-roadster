SELECT
    COALESCE(NULLIF(TRIM(v.apex_name), ''), 'Unknown') AS apex_name,
    EXTRACT(YEAR FROM v.event_start_date)::int AS yr,
    EXTRACT(MONTH FROM v.event_start_date)::int AS mo,
    CASE
        WHEN COALESCE(v.course_type_id, v.course_type_code)::text IN ({{GENERAL_IDS}}) THEN 'general'
        WHEN COALESCE(v.course_type_id, v.course_type_code)::text IN ({{VACATION_IDS}}) THEN 'vacation'
        WHEN COALESCE(v.course_type_id, v.course_type_code)::text IN ({{IP2_IDS}}) THEN 'ip2'
    END AS category,
    COUNT(DISTINCT v.global_event_id) AS courses_count,
    COALESCE(SUM(v.total_registered_participants), 0) AS pax_count
FROM v_llm_secure_event_summary v
WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
  AND COALESCE(v.course_type_id, v.course_type_code)::text IN ({{ALL_IDS}})
  AND v.event_start_date >= :date_from
  AND v.event_start_date < :date_to_exclusive
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4
