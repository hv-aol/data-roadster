SELECT
    v.course_type AS course_type_id,
    COALESCE(cm.course_name, v.course_type) AS course_name,
    COUNT(DISTINCT v.global_event_id) AS courses_taught,
    COALESCE(SUM(v.participants_attended), 0) AS total_participants,
    ROUND(AVG(v.participants_attended)::numeric, 1) AS avg_participants_per_course
FROM v_llm_secure_teacher_performance v
LEFT JOIN llm_course_id_mapping cm
  ON v.course_type::text = cm.course_type_id::text
 AND v.desk_id = cm.desk_id
WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
  AND {{WHERE_CLAUSE}}
GROUP BY v.course_type, COALESCE(cm.course_name, v.course_type)
ORDER BY total_participants DESC, courses_taught DESC
