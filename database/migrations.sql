-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- PROJECTS TABLE
CREATE TABLE IF NOT EXISTS projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    user_id UUID NOT NULL, -- Supabase auth.users references
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- Enable RLS on Projects
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can access their own projects" 
    ON projects FOR ALL 
    USING (auth.uid() = user_id);

-- MEDIA ASSETS TABLE (inputs/outputs stored in S3/Supabase Storage)
CREATE TABLE IF NOT EXISTS media_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    storage_path TEXT NOT NULL, -- S3/Bucket path
    file_size BIGINT,
    width INTEGER,
    height INTEGER,
    duration DOUBLE PRECISION,
    fps DOUBLE PRECISION,
    orientation TEXT, -- 'landscape', 'vertical', 'square'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- Enable RLS on Media Assets
ALTER TABLE media_assets ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can access media assets in their own projects" 
    ON media_assets FOR ALL 
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));

-- EDIT JOBS TABLE
CREATE TABLE IF NOT EXISTS edit_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    input_asset_id UUID REFERENCES media_assets(id) ON DELETE SET NULL,
    output_asset_id UUID REFERENCES media_assets(id) ON DELETE SET NULL,
    target_format TEXT NOT NULL, -- 'original', 'landscape', 'vertical'
    status TEXT NOT NULL DEFAULT 'PENDING',
    progress INTEGER NOT NULL DEFAULT 0,
    edit_plan JSONB,
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- Enable RLS on Edit Jobs
ALTER TABLE edit_jobs ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can access edit jobs in their own projects" 
    ON edit_jobs FOR ALL 
    USING (project_id IN (SELECT id FROM projects WHERE user_id = auth.uid()));
