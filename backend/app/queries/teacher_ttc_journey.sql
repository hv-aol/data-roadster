SELECT
    b.teacher_code,
    a.global_teacher_id,
    a.course_type,
    a.ttc_year,
    a.course_type_id
FROM
    teacher_course_type a,
    teacher b
WHERE
    a.global_teacher_id = b.global_teacher_id
    AND UPPER(b.teacher_code) = UPPER(:teacher_code)
    AND (a.course_type_id IS NOT NULL AND TRIM(a.course_type_id::text) <> '')
ORDER BY
    a.ttc_year,
    b.teacher_code DESC
