SELECT
    v.program_id,
    MAX(v.course_name) AS course_event_name,
    MAX(v.course_type) AS course_type_id,
    MAX(COALESCE(cm.course_name, v.course_type)) AS course_type_name,
    MAX(v.event_start_date) AS event_start_date,
    MAX(v.event_city) AS event_city,
    MAX(v.event_district) AS event_district,
    MAX(v.event_state) AS event_state,
    MAX(v.apex_name) AS apex_name,
    MAX(v.desk_name) AS desk_name,
    COUNT(DISTINCT v.teacher_code) AS teacher_count,
    STRING_AGG(DISTINCT v.teacher_code || ' (' || v.teacher_name || ')', ', ') AS teachers,
    COALESCE(SUM(v.participants_attended), 0) AS participants_attended
FROM v_llm_secure_teacher_performance v
LEFT JOIN llm_course_id_mapping cm
  ON v.course_type::text = cm.course_type_id::text
 AND v.desk_id = cm.desk_id
WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
  AND {{WHERE_CLAUSE}}
GROUP BY v.program_id
ORDER BY MAX(v.event_start_date) DESC
LIMIT 1000000
