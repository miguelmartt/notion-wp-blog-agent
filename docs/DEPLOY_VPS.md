# DEPLOY_VPS

For Ubuntu and Debian. On AlmaLinux and Rocky only the packages change. The agent runs with a user of its own that can only write to its data folder: if somebody took it over, they couldn't change the code or read anything else on the server.

## Install

```bash
sudo apt install git python3-venv     # AlmaLinux and Rocky: sudo dnf install git python3.12
sudo useradd --system --home /var/lib/notion-wp-blog-agent --shell /usr/sbin/nologin blogagent
sudo git clone https://github.com/miguelmartt/notion-wp-blog-agent.git /opt/notion-wp-blog-agent
cd /opt/notion-wp-blog-agent
sudo python3 -m venv venv
sudo ./venv/bin/pip install -r requirements.txt     # with Anthropic: requirements-anthropic.txt
sudo install -d -o blogagent -g blogagent -m 0750 /var/lib/notion-wp-blog-agent
sudo cp .env.example .env
sudo cp wp_credentials.example.json wp_credentials.json
sudo chown root:blogagent .env wp_credentials.json
sudo chmod 640 .env wp_credentials.json
```

Fill in both files. In `.env`, set the data folder as well:

```bash
DATA_DIR=/var/lib/notion-wp-blog-agent
```

On AlmaLinux 9 and Rocky 9, create the venv with `python3.12 -m venv venv`: the system's Python is 3.9. The agent works with it, but several libraries no longer publish fixes for that version.

## Each WordPress, once

1. **A user just for the agent,** `automatizacion` for example, with the **Author** or **Contributor** role. Never Administrator or Editor: without `unfiltered_html`, WordPress also filters everything the agent sends. A Contributor can only save drafts, which is all it takes.
   In exchange, neither can sign as another person. With `AUTHOR_MAP_JSON`, the agent tries and, if it can't, the draft stays in its own name: change it when you publish.
2. **In `wp-config.php`,** above "That's all, stop editing!":
   ```php
   define('DISALLOW_UNFILTERED_HTML', true);
   ```
   It takes `unfiltered_html` away from every role, administrators included.
3. **An application password:** *Users → automatizacion → Application Passwords*. Paste it in `wp_credentials.json`, with the site's `https://` URL as the key, the same one as in Notion.
4. **If you use Yoast,** let the API write the SEO title and description. In the child theme's `functions.php` or in a plugin of your own:
   ```php
   add_action('rest_api_init', function () {
     foreach (['_yoast_wpseo_title', '_yoast_wpseo_metadesc'] as $campo) {
       register_meta('post', $campo, [
         'type' => 'string',
         'single' => true,
         'show_in_rest' => true,
         'auth_callback' => function () { return current_user_can('edit_posts'); },
       ]);
     }
   });
   ```
   Without it the draft is created all the same, and both texts are in the note for you to paste.

## Check it and test it

As the agent's user, to see what the cron will see:

```bash
sudo -u blogagent ./venv/bin/python blog_automation.py comprobar
```

When it says `Todo listo`, set one row to `Pendiente` and generate it. With `DRY_RUN=true` you only get a preview:

```bash
sudo -u blogagent ./venv/bin/python blog_automation.py --limite 1
```

If you like it, set `DRY_RUN=false`. They are still drafts: the agent doesn't publish.

## Log

```bash
sudo install -o blogagent -g adm -m 0640 /dev/null /var/log/notion-wp-blog.log
```

In `/etc/logrotate.d/notion-wp-blog`:

```
/var/log/notion-wp-blog.log {
    su root adm
    weekly
    rotate 8
    compress
    delaycompress
    missingok
    notifempty
    create 0640 blogagent adm
}
```

`su` has to be `root adm`, not the agent's user, which can't rename files in `/var/log`. Once there is something in the log, make sure it really rotates: this should leave a `.1` file.

```bash
sudo logrotate --force /etc/logrotate.d/notion-wp-blog && ls -l /var/log/notion-wp-blog.log*
```

Secrets are redacted before they reach the log, but it does have your clients' URLs and keywords.

## Cron

`sudo crontab -u blogagent -e`:

```cron
*/30 * * * * cd /opt/notion-wp-blog-agent && umask 027 && timeout 6h ./venv/bin/python blog_automation.py >> /var/log/notion-wp-blog.log 2>&1
```

If a run takes longer than the interval, the next one sees the lock and leaves. `timeout` ends a run that gets stuck, so that it doesn't hold the lock forever.

**So that you find out when it stops working,** use a cron monitor, the kind that alerts you when a ping doesn't arrive. The program exits with 0 only if everything went well, so the ping goes at the end of the same line:

```cron
*/30 * * * * cd /opt/notion-wp-blog-agent && umask 027 && timeout 6h ./venv/bin/python blog_automation.py >> /var/log/notion-wp-blog.log 2>&1 && curl -fsS -m 10 -o /dev/null https://your-monitor.example/your-id
```

It covers what Telegram can't: a server that is switched off or a cron that doesn't start.

## Update

```bash
cd /opt/notion-wp-blog-agent
sudo git pull
sudo ./venv/bin/pip install -r requirements.txt
sudo -u blogagent ./venv/bin/python blog_automation.py comprobar
```

Read the version's notes in [CHANGELOG.md](../CHANGELOG.md) first.

### From 1.1

It keeps working with the folder as it was: without `DATA_DIR`, the agent writes in the project's folder. To move to the layout above, before `git pull`:

```bash
cd /opt/notion-wp-blog-agent
sudo chown -R root:root .
sudo chown root:blogagent .env wp_credentials.json
sudo chmod 640 .env wp_credentials.json
sudo install -d -o blogagent -g blogagent -m 0750 /var/lib/notion-wp-blog-agent
printf '\nDATA_DIR=/var/lib/notion-wp-blog-agent\n' | sudo tee -a .env > /dev/null
```

## Optional: an egress firewall

The agent already refuses to download pages from internal addresses. This makes the kernel refuse too, for that user and for any program. It leaves the local DNS reachable:

```bash
sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d 127.0.0.53 -p udp --dport 53 -j ACCEPT
sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d 127.0.0.53 -p tcp --dport 53 -j ACCEPT
for net in 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
  sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d "$net" -j REJECT
done
sudo ip6tables -A OUTPUT -m owner --uid-owner blogagent -d ::1/128,fc00::/7,fe80::/10 -j REJECT
```

If your DNS server is on another address (look at `/etc/resolv.conf`), change `127.0.0.53`. Make the rules permanent with your system's tool: `iptables-persistent`, `nftables`…

## Costs

Set a spending limit with your AI provider. Prices and what to expect: [COSTS.md](COSTS.md).
