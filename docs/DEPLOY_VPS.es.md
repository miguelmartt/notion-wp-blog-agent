# DEPLOY_VPS (ES) — [English here](DEPLOY_VPS.md)

Para Ubuntu y Debian. En AlmaLinux y Rocky solo cambian los paquetes. El agente corre con un usuario propio que solo puede escribir en su carpeta de datos: si alguien se hiciera con él, no podría cambiar el código ni leer nada más del servidor.

## Instalar

```bash
sudo apt install git python3-venv     # AlmaLinux y Rocky: sudo dnf install git python3.12
sudo useradd --system --home /var/lib/notion-wp-blog-agent --shell /usr/sbin/nologin blogagent
sudo git clone https://github.com/miguelmartt/notion-wp-blog-agent.git /opt/notion-wp-blog-agent
cd /opt/notion-wp-blog-agent
sudo python3 -m venv venv
sudo ./venv/bin/pip install -r requirements.txt     # con Anthropic: requirements-anthropic.txt
sudo install -d -o blogagent -g blogagent -m 0750 /var/lib/notion-wp-blog-agent
sudo cp .env.example .env
sudo cp wp_credentials.example.json wp_credentials.json
sudo chown root:blogagent .env wp_credentials.json
sudo chmod 640 .env wp_credentials.json
```

Rellena los dos ficheros. En `.env`, pon también la carpeta de datos:

```bash
DATA_DIR=/var/lib/notion-wp-blog-agent
```

En AlmaLinux 9 y Rocky 9, crea el venv con `python3.12 -m venv venv`: el Python del sistema es el 3.9. El agente funciona con él, pero varias librerías ya no publican arreglos para esa versión.

## Cada WordPress, una vez

1. **Un usuario solo para el agente,** por ejemplo `automatizacion`, con rol **Autor** o **Colaborador**. Nunca Administrador ni Editor: sin `unfiltered_html`, WordPress también filtra todo lo que manda el agente. Un Colaborador solo puede guardar borradores, y no hace falta más.
   A cambio, ninguno puede firmar como otra persona. Con `AUTHOR_MAP_JSON`, el agente lo intenta y, si no le dejan, el borrador se queda a su nombre: cámbialo al publicar.
2. **En `wp-config.php`,** encima de "¡Eso es todo, deja de editar!":
   ```php
   define('DISALLOW_UNFILTERED_HTML', true);
   ```
   Quita `unfiltered_html` a todos los roles, también a los administradores.
3. **Una contraseña de aplicación:** *Usuarios → automatizacion → Contraseñas de aplicación*. Pégala en `wp_credentials.json`, con la URL `https://` de la web como clave, la misma que en Notion.
4. **Si usas Yoast,** deja que la API escriba el título y la descripción SEO. En el `functions.php` del tema hijo o en un plugin tuyo:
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
   Sin esto el borrador se crea igual, y los dos textos van en la nota para que los pegues.

## Comprobar y probar

Con el usuario del agente, para ver lo mismo que verá el cron:

```bash
sudo -u blogagent ./venv/bin/python blog_automation.py comprobar
```

Cuando diga `Todo listo`, pon una fila en `Pendiente` y genérala. Con `DRY_RUN=true` solo deja una vista previa:

```bash
sudo -u blogagent ./venv/bin/python blog_automation.py --limite 1
```

Si te convence, pon `DRY_RUN=false`. Siguen siendo borradores: el agente no publica.

## Log

```bash
sudo install -o blogagent -g adm -m 0640 /dev/null /var/log/notion-wp-blog.log
```

En `/etc/logrotate.d/notion-wp-blog`:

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

En `su` va `root adm`, no el usuario del agente, que no puede renombrar ficheros en `/var/log`. Cuando ya haya algo en el log, comprueba que rota de verdad: esto tiene que dejar un fichero `.1`.

```bash
sudo logrotate --force /etc/logrotate.d/notion-wp-blog && ls -l /var/log/notion-wp-blog.log*
```

Los secretos se tapan antes de llegar al log, pero sí lleva las URLs y las keywords de tus clientes.

## Cron

`sudo crontab -u blogagent -e`:

```cron
*/30 * * * * cd /opt/notion-wp-blog-agent && umask 027 && timeout 6h ./venv/bin/python blog_automation.py >> /var/log/notion-wp-blog.log 2>&1
```

Si una ejecución dura más que el intervalo, la siguiente ve el bloqueo y se va. `timeout` corta la que se quede colgada, para que no retenga el bloqueo para siempre.

**Para enterarte cuando deje de funcionar,** usa un monitor de cron, de los que avisan si no les llega un ping. El programa solo sale con 0 si todo ha ido bien, así que el ping va al final de la misma línea:

```cron
*/30 * * * * cd /opt/notion-wp-blog-agent && umask 027 && timeout 6h ./venv/bin/python blog_automation.py >> /var/log/notion-wp-blog.log 2>&1 && curl -fsS -m 10 -o /dev/null https://tu-monitor.example/tu-id
```

Cubre lo que Telegram no puede: un servidor apagado o un cron que no arranca.

## Actualizar

```bash
cd /opt/notion-wp-blog-agent
sudo git pull
sudo ./venv/bin/pip install -r requirements.txt
sudo -u blogagent ./venv/bin/python blog_automation.py comprobar
```

Antes, lee las notas de la versión en [CHANGELOG.md](../CHANGELOG.md).

### Desde la 1.1

Sigue funcionando con la carpeta como estaba: sin `DATA_DIR`, el agente escribe en la del proyecto. Para pasar al reparto de arriba, antes del `git pull`:

```bash
cd /opt/notion-wp-blog-agent
sudo chown -R root:root .
sudo chown root:blogagent .env wp_credentials.json
sudo chmod 640 .env wp_credentials.json
sudo install -d -o blogagent -g blogagent -m 0750 /var/lib/notion-wp-blog-agent
printf '\nDATA_DIR=/var/lib/notion-wp-blog-agent\n' | sudo tee -a .env > /dev/null
```

## Opcional: firewall de salida

El agente ya se niega a descargar páginas de direcciones internas. Con esto se niega también el kernel, para ese usuario y con cualquier programa. Deja accesible el DNS local:

```bash
sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d 127.0.0.53 -p udp --dport 53 -j ACCEPT
sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d 127.0.0.53 -p tcp --dport 53 -j ACCEPT
for net in 127.0.0.0/8 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
  sudo iptables -A OUTPUT -m owner --uid-owner blogagent -d "$net" -j REJECT
done
sudo ip6tables -A OUTPUT -m owner --uid-owner blogagent -d ::1/128,fc00::/7,fe80::/10 -j REJECT
```

Si tu servidor DNS está en otra dirección (mira `/etc/resolv.conf`), cambia `127.0.0.53`. Haz permanentes las reglas con la herramienta de tu sistema: `iptables-persistent`, `nftables`…

## Costes

Pon un límite de gasto en tu proveedor de IA. Precios y qué esperar: [COSTS.es.md](COSTS.es.md).
