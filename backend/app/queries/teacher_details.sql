SELECT
    global_teacher_id,
    teacher_code,
    teacher_name,
    CASE
        WHEN teacher_birth_date IS NOT NULL
        THEN (EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER - EXTRACT(YEAR FROM teacher_birth_date)::INTEGER)
        ELSE NULL
    END AS teacher_age,
    teacher_birth_date,
    teacher_gender,
    teacher_email,
    teacher_phone,
    teacher_city,
    teacher_district,
    teacher_state,
    teacher_country,
    teacher_apex,
    "full_time/part_time" AS employment_type,
    "active/inactive" AS teacher_status,
    ttc_year
FROM view_teacher
WHERE UPPER(teacher_code) = UPPER(:teacher_code)
LIMIT 1
