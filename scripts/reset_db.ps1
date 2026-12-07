# DANGER: deletes the local database and recreates the empty schema.
$answer = Read-Host "This deletes ALL local database data. Type YES to continue"
if ($answer -ne "YES") { exit }
docker compose down -v
docker compose up -d
