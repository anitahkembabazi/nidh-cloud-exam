-- Cover the summary grouping and the facility lookup used during E3.
CREATE INDEX IF NOT EXISTS e3_district_vaccine_child
ON vaccination_dose (district_id, vaccine_code, child_id);

CREATE INDEX IF NOT EXISTS e3_facility_district_vaccine
ON vaccination_dose (facility_id, district_id, vaccine_code);
