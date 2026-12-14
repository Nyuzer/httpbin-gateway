# httpbin gateway

Асинхронний шлюз до [httpbin](https://httpbin.org) на FastAPI + httpx.

## Запуск

```bash
docker compose up --build
```

Сервіс буде на <http://localhost:8000>, Swagger — на <http://localhost:8000/docs>.
Локальний httpbin піднімається разом із ним, додаткових налаштувань не потрібно.

## Приклади

```bash
# JSON / GET: відповідь httpbin + "patched": true
curl "http://localhost:8000/get?foo=bar"

# JSON / POST: {"form": <надісланий JSON>, "origin": "..."}
curl -X POST http://localhost:8000/post -H "Content-Type: application/json" -d '{"name": "Ivan", "tags": [1, 2]}'

# HTML: слово «so» замінено на «#so#»
curl http://localhost:8000/html

# Стрімінг байтів (-N вимикає буферизацію в самому curl)
curl -N http://localhost:8000/stream/50000 --output bytes.bin
```

httpbin віддає через `/stream-bytes` не більше 102400 байтів, навіть якщо `n` більше.

## Помилки

| Ситуація | Відповідь |
|---|---|
| upstream відхилив з'єднання, повернув не 2xx або некоректне тіло | 502 |
| upstream не відповів вчасно (таймаут підключення або читання) | 504 |
| невалідний JSON у `POST /post`, від'ємне або нечислове `n` | 422 |
| задовгий query у `GET /get` | 414 |

Перевірити: `docker compose stop httpbin`, потім `curl -i http://localhost:8000/get`.
Буде 504 або 502: це залежить від того, як швидко Docker DNS повідомить, що контейнера немає.

## Налаштування

| Змінна | За замовчуванням | Опис |
|---|---|---|
| `UPSTREAM_URL` | `http://httpbin` | базова адреса upstream |
| `CONNECT_TIMEOUT` | `2` | секунд на встановлення з'єднання |
| `READ_TIMEOUT` | `10` | найдовша пауза між порціями даних, секунд |

Змінні можна задати в оточенні або у файлі `.env` поруч із `docker-compose.yml`, наприклад:

```
UPSTREAM_URL=https://httpbin.org
```

## Тести та лінтер

Потрібен [uv](https://docs.astral.sh/uv/) (`pip install uv`). Він сам встановить Python 3.12 і залежності.

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
```

## Структура

```
app/
  main.py      створення застосунку, спільний HTTP-клієнт, обробник помилок
  config.py    налаштування зі змінних оточення
  routes.py    ендпоінти
  upstream.py  запити до httpbin, переклад помилок httpx у 502/504
  schemas.py   моделі відповідей
tests/         pytest із замоканим upstream
```
