# DANGER: deletes the local database. `docker compose up -d` then lets Flyway recreate every table and view.
$answer = Read-Host "This deletes ALL local database data. Type YES to continue"
if ($answer -ne "YES") { exit }
docker compose down -v
docker compose up -d
