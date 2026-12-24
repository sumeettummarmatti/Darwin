# Put HiRa online

HiRa is **one container** that holds the website, the server and its database. Any machine with Docker can run it.

**You need:** a Linux server with 2 GB of memory and 5 GB of free disk, [Docker](https://docs.docker.com/engine/install/) with Compose 2.24 or newer, and a web address that points to the server.

## 1. Get the code

```bash
git clone -b deploy https://github.com/sumeettummarmatti/Darwin.git hira
cd hira
```

The repository is private, so sign in to GitHub on the server first, or add a read-only deploy key. The `deploy` branch only gets versions that passed every check.

## 2. Choose your settings

```bash
cp .env.example .env
echo "SETU_SESSION_SECRET=$(openssl rand -hex 32)" >> .env      # keeps people signed in after a restart
```

Optional: add `GROQ_API_KEY` for real AI models, and `SETU_DEMO_PASSWORD` to change the shared demo password. `.env` never goes to GitHub or into the image.

## 3. Start it

**With your own web address and automatic HTTPS** (ports 80 and 443 must be open and free):

```bash
HIRA_DOMAIN=hr.example.com docker compose --profile https up -d --build
```

**Behind a proxy you already have:** run `docker compose up -d --build`, then point the proxy at `127.0.0.1:8000`. Use `HIRA_PORT` if that port is taken.

## 4. Check it

```bash
curl -s http://127.0.0.1:8000/api/health        # should say "ok":true
```

Then open your web address and sign in.

## Update

```bash
git pull
docker compose up -d --build                    # add the same HIRA_DOMAIN and --profile https if you used them
```

What people did in HiRa is kept.

## Back up, restore and start fresh

```bash
# back up to a file in this folder
docker compose stop hira
docker compose run --rm --no-deps -v "$PWD":/backup hira tar czf /backup/hira-backup.tgz -C /app/var .
docker compose start hira

# restore that file
docker compose stop hira
docker compose run --rm --no-deps -v "$PWD":/backup hira sh -c 'find /app/var -mindepth 1 -delete && tar xzf /backup/hira-backup.tgz -C /app/var'
docker compose start hira
```

To go back to the first demo day, press **Demo → Reset** in HiRa. This clears everything people have done.

## Hosts that build from GitHub

Services such as Render, Railway or Fly.io can build the `Dockerfile` directly. We have not tried each one. They need:

- the **`deploy`** branch
- a **permanent disk at `/app/var`**, or every restart loses the data
- at least 1 GB of memory, and **one** instance only, because the database is a file
- the health check path `/api/health`

HiRa listens on the port in `PORT` if the host sets one, and on 8000 otherwise.

## Before you share the link

- **Invented data only.** Never load real employee details.
- **Everyone shares one demo.** Anyone who can sign in can also reset it. While the default password is in use, it is shown on the sign-in page.
- A Groq key pasted into **Safety controls → Real AI** is lost when the container is rebuilt. Put it in `.env` to keep it.

## Something wrong?

| Problem | Try |
|---|---|
| The page does not open | `docker compose ps`, then `docker compose logs hira` |
| "Port is already allocated" | Choose another: `HIRA_PORT=9000 docker compose up -d` |
| No HTTPS certificate | Check that the web address points to this server and that ports 80 and 443 are open, then `docker compose logs web` |

Our own live server is set up a little differently: see [docs/DEPLOY_OUR_SERVER.md](docs/DEPLOY_OUR_SERVER.md).
