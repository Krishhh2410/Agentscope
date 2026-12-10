# Deploying AgentScope on AWS (EC2)

**What you get:** the dashboard on its own URL, protected by a username and password. Agents and CI send data with an
API key. Postgres and the API are never exposed to the internet; only Caddy (ports 80/443) is.

## 1. Launch the server
1. AWS Console > **EC2 > Launch instance**. Name: `agentscope`.
2. Image: **Ubuntu Server 24.04 LTS**. Type: **t3.small** (2 GB RAM, about $15/month; stop it when you are not demoing).
   A t3.micro works only if it is free-tier eligible in your account, and the first build will be slow.
3. Key pair: create one and keep the `.pem` file safe. Storage: **20 GB**.
4. Security group: **SSH (22) from My IP**, **HTTP (80)** and **HTTPS (443)** from Anywhere.
5. Launch, then **EC2 > Elastic IPs > Allocate** and **Associate** it with the instance, so the address never changes.
   (Release it when you delete the project. Unused Elastic IPs cost money.)

## 2. Optional but recommended: a free domain for HTTPS
Without HTTPS, your dashboard password travels unencrypted. Get a free name at duckdns.org
(for example `agentscope-krish.duckdns.org`) and point it at your Elastic IP. Caddy then gets the certificate itself.

## 3. Install
1. EC2 > select the instance > **Connect > EC2 Instance Connect > Connect** (a terminal opens in the browser).
2. Run:
   ```bash
   git clone https://github.com/Krishhh2410/Agentscope.git
   cd Agentscope
   bash deploy/setup.sh
   ```
3. Answer the prompts (domain, username, password, optional Groq key). **Copy the API key it prints.**
4. Open the URL it prints and log in.

## 4. Send data to it
```powershell
$env:AGENTSCOPE_ENDPOINT="https://your-domain"
$env:AGENTSCOPE_API_KEY="the-key-from-setup"
python examples/failure_demo.py
```
`agentscope.init(project=...)` picks both variables up automatically; no code changes needed.

## 5. Update later
On the server: `cd Agentscope && git pull && bash deploy/setup.sh`

## Cost and safety
- Stop the instance when not in use (EC2 > Instance state > Stop). Set a **Budgets** alert at $5.
- Traces contain prompts. Keep the password strong, and do not point real customer data at a public demo.
- If a key leaks, delete it and make a new one (Groq console / edit `.env.prod` and re-run `bash deploy/setup.sh`).
