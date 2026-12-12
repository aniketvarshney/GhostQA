# Deploy GhostQA

## Render reviewer demo

In the [Render dashboard](https://dashboard.render.com/), create a **Blueprint** and select this repository. The root `render.yaml` provisions a free Docker web service and Render Postgres. Generate a password hash locally and paste the hash into the Blueprint prompt for `GHOSTQA_DEMO_PASSWORD_HASH`.

On macOS, copy just the hash to your clipboard with this command. Enter your chosen password when prompted.

```bash
htpasswd -nB reviewer | cut -d: -f2- | tr -d '\r\n' | pbcopy
```

You can also generate a hash with Caddy.

```bash
docker run --rm -it caddy:2-alpine caddy hash-password
```

Open the service’s `onrender.com` HTTPS URL when Render marks it live. Sign in as `reviewer` with the password you chose and click **Run demo test**. The expected finding is **Advertised page failed to load**, with HTTP 404 evidence. The hosted setup runs only the bundled Workshop in deterministic mode.

The free service sleeps when idle. Render's free database expires after 30 days, and the web service's ephemeral filesystem can lose screenshots on restart or redeploy. [Render free-tier limits](https://render.com/docs/free)

## Docker Compose on a VM

This Compose stack serves GhostQA over HTTPS with a password-protected login. In private mode it includes the full testing form and accepts URLs on your hostname allowlist. Only Caddy publishes ports. PostgreSQL, the testing API, and Workshop stay inside the stack.

Use a Docker-capable VM and point a DNS name such as `ghostqa.example.com` at it. Allow incoming TCP ports 80 and 443 so Caddy can issue a public TLS certificate. [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)

From the GhostQA directory on the VM, prepare the deployment environment.

```bash
cp deploy/.env.example deploy/.env
chmod 600 deploy/.env
openssl rand -hex 32
docker run --rm -it caddy:2-alpine caddy hash-password
```

In `deploy/.env`, set `GHOSTQA_DEMO_SITE` to the hostname and `GHOSTQA_DEMO_ORIGIN` to its full HTTPS origin. Put the random hexadecimal value in `GHOSTQA_DB_PASSWORD`. Choose a separate login password when Caddy prompts. Put the resulting bcrypt hash between single quotes in `GHOSTQA_DEMO_PASSWORD_HASH`. The login username is `GHOSTQA_ACCESS_USER`. [Caddy basic authentication](https://caddyserver.com/docs/caddyfile/directives/basic_auth)

## Private testing

The example environment enables private mode with `GHOSTQA_DEMO_ONLY=false`. Add each hostname you own or are authorized to test to the JSON allowlist. For example, keep the first entry for the bundled Workshop and replace the second with your staging hostname.

```dotenv
GHOSTQA_ALLOWED_HOSTS=["127.0.0.1","staging.example.com"]
```

Start the services.

```bash
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --build --wait
```

Open `https://ghostqa.example.com/#new` and sign in with the configured username and password. Enter the full test URL. Set **Additional origins** when a test needs another approved hostname. Each run is scoped to the exact origins it declares. The hosted browser connects only to public addresses, with the bundled Workshop on port 8765 as its single loopback exception.

After changing the approved hostnames, reload the backend and Workshop so they share the updated network namespace.

```bash
docker compose --env-file deploy/.env -f deploy/compose.yaml up -d --force-recreate backend demo
```

Set a dedicated `GHOSTQA_GROQ_API_KEY` on the server to use AI modes. Deterministic mode works without a key. The default model limits are eight inference requests and 12,000 budgeted tokens per run, with a separate cap for throttled attempts. Change `GHOSTQA_MAX_REQUESTS` and `GHOSTQA_MAX_TOKENS` in the deployment environment if needed.

## Workshop-only recruiter demo

For a separate reviewer instance, use a separate Compose project and environment file so it has its own run history. Run it on a separate host or configure a separate HTTPS listener. Set `GHOSTQA_DEMO_ONLY=true` and `GHOSTQA_ACCESS_USER=reviewer`. Build the frontend again when switching modes.

```bash
docker compose -p ghostqa-reviewer --env-file deploy/reviewer.env -f deploy/compose.yaml up -d --build --wait
```

The reviewer clicks **Run demo test** to check the setup guide. The expected finding is **Advertised page failed to load**, with an HTTP 404 response in its evidence. The demo shares one browser slot and a 20-run limit over the preceding 24 hours. Each run gets six actions and 45 seconds. Set `GHOSTQA_DEMO_ALLOW_AI=true` and a dedicated Groq key to offer AI mode.

For private mode, stop the deployment with `docker compose --env-file deploy/.env -f deploy/compose.yaml stop`. The deployment volumes preserve run history and certificates.
