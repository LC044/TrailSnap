param(
  [int]$Year = 2026,
  [string]$Container = "trailsnap-postgres",
  [string]$DbUser = "trailsnap",
  [string]$DbName = "trailsnap",
  [string]$OutFile = ""
)
$ErrorActionPreference = "Stop"
if (-not $OutFile) { $OutFile = Join-Path $PSScriptRoot "exports\trailsnap-$Year.json" }
$sql = @"
select jsonb_build_object(
  'year', $Year,
  'source', 'TrailSnap local Postgres',
  'totalPhotosAll', (select count(*) from photos where is_deleted=false),
  'photos', coalesce((
    select jsonb_agg(x order by x.photo_time)
    from (
      select p.id, p.filename, p.file_path,
        to_char(p.photo_time, 'YYYY-MM-DD"T"HH24:MI:SS') as photo_time,
        p.width, p.height, p.file_type::text, p.image_type::text,
        coalesce(m.city, '') as city, coalesce(m.province, '') as province, coalesce(m.district, '') as district,
        m.latitude, m.longitude, coalesce(m.make, '') as make, coalesce(m.model, '') as model,
        m.shooting_params,
        coalesce(d.description, '') as description, d.quality_score, d.memory_score,
        coalesce(d.tags, '[]'::json) as tags,
        coalesce(c.dominant_colors, '[]'::json) as colors
      from photos p
      left join photo_metadata m on m.photo_id = p.id
      left join image_descriptions d on d.photo_id = p.id
      left join photo_colors c on c.photo_id = p.id
      where p.is_deleted = false and extract(year from p.photo_time) = $Year
    ) x
  ), '[]'::jsonb),
  'trainTickets', coalesce((
    select jsonb_agg(jsonb_build_object(
      'code', train_code, 'from', departure_station, 'to', arrival_station,
      'date', to_char(date_time, 'YYYY-MM-DD'), 'km', total_mileage
    ) order by date_time)
    from train_tickets
    where extract(year from date_time) = $Year and total_mileage > 0 and total_mileage < 20000
  ), '[]'::jsonb)
);
"@
$json = docker exec $Container psql -U $DbUser -d $DbName -t -A -c $sql
if (-not $json) { throw "psql returned no data" }
$text = ($json -join "`n").Trim()
[System.IO.File]::WriteAllText($OutFile, $text, [System.Text.UTF8Encoding]::new($false))
Write-Output "exported $OutFile ($($text.Length) chars)"