SELECT
    v.teacher_code,
    v.teacher_name,
    vt.teacher_apex AS base_apex,
    v.employment_type,
    COUNT(DISTINCT v.global_event_id) AS courses_taught,
    COALESCE(SUM(v.participants_attended), 0) AS total_participants,
    ROUND(AVG(v.participants_attended)::numeric, 1) AS avg_participants_per_course
FROM v_llm_secure_teacher_performance v
JOIN view_teacher vt
  ON v.global_teacher_id = vt.global_teacher_id
WHERE COALESCE(v.event_status, 'Not Cancelled') != 'Cancelled'
  AND {{WHERE_CLAUSE}}
GROUP BY v.teacher_code, v.teacher_name, vt.teacher_apex, v.employment_type
ORDER BY total_participants DESC, courses_taught DESC
LIMIT 1000000
