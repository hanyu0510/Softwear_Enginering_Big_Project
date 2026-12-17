-- Reference for installations that already applied the initial visualization
-- migration. App startup checks table columns before applying these changes;
-- do not run this reference twice manually.
ALTER TABLE outfits ADD COLUMN visualization_plan TEXT;
ALTER TABLE outfit_visualizations ADD COLUMN recommendation_version VARCHAR(80);
ALTER TABLE outfit_visualizations ADD COLUMN recommendation_snapshot JSON;
ALTER TABLE outfit_visualizations ADD COLUMN model_reference JSON;
ALTER TABLE outfit_visualizations ADD COLUMN subject_file_id VARCHAR(40);
