# Travel Expense System

Εφαρμογή Django για την καταχώριση και έγκριση εξόδων ταξιδιών.

## Περιβαλλοντικές μεταβλητές

| Μεταβλητή | Περιγραφή |
|---|---|
| `SECRET_KEY` | Μυστικό κλειδί Django (μακρύ, τυχαίο, μοναδικό για κάθε περιβάλλον) |
| `DEBUG` | `True` μόνο για τοπική ανάπτυξη. Σε παραγωγή: `False` |
| `ALLOWED_HOSTS` | Λίστα hosts χωρισμένη με κόμμα, π.χ. `localhost,127.0.0.1` |
| `DATABASE_URL` | Σύνδεση με τη βάση, π.χ. `postgres://χρήστης:κωδικός@host:5432/όνομα`. Αν λείπει, χρησιμοποιείται τοπική SQLite |
| `DJANGO_SUPERUSER_USERNAME` | Όνομα του πρώτου διαχειριστή (δημιουργείται αυτόματα στην εκκίνηση) |
| `DJANGO_SUPERUSER_EMAIL` | Email του διαχειριστή |
| `DJANGO_SUPERUSER_PASSWORD` | Κωδικός του διαχειριστή |

Μην αποθηκεύετε ποτέ κωδικούς ή κλειδιά μέσα στο repository.

## Τοπική εκκίνηση με Docker Compose

```bash
docker compose up --build
```

Η εφαρμογή ανοίγει στο http://localhost:8000. Οι πίνακες της βάσης δημιουργούνται
αυτόματα (`migrate`). Για να φτιάξετε διαχειριστή:

```bash
docker compose exec web python manage.py createsuperuser
```

Οι κωδικοί που φαίνονται στο `docker-compose.yml` αφορούν μόνο την τοπική βάση.

## Τρέξιμο των tests

```bash
docker compose exec web python manage.py test
```

## Παραγωγή (Render)

- Η εφαρμογή τρέχει με `gunicorn` (βλ. `Dockerfile`) και σερβίρει τα static αρχεία με `whitenoise`.
- Η βάση PostgreSQL συνδέεται μέσω της μεταβλητής `DATABASE_URL` (Internal Database URL από τη σελίδα της βάσης).
- Κάθε εκκίνηση εκτελεί αυτόματα `migrate`.
- Ορίστε `DEBUG=False` και δικό σας `SECRET_KEY`.# Travel Expense System

## Περιβαλλοντικές μεταβλητές (.env)
Ορίστε τις παρακάτω μεταβλητές περιβάλλοντος:
- `SECRET_KEY`: μυστικό κλειδί Django
- `DEBUG`: `True` ή `False`
- `POSTGRES_DB`: όνομα βάσης PostgreSQL
- `POSTGRES_USER`: χρήστης βάσης PostgreSQL
- `POSTGRES_PASSWORD`: κωδικός βάσης PostgreSQL
- `POSTGRES_HOST`: host βάσης (π.χ. `db` στο Docker Compose)
- `POSTGRES_PORT`: θύρα βάσης (π.χ. `5432`)

## Εκκίνηση με Docker Compose
```bash```
docker compose up --build
