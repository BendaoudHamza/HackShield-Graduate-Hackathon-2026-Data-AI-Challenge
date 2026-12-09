.DEFAULT_GOAL := start

.PHONY: start stop status logs help

start:
	docker compose up --build --detach --wait
	@address=$$(docker compose port web 3000) && printf '\nClaimShield is running at http://%s\n' "$$address"

stop:
	docker compose stop

status:
	docker compose ps --all

logs:
	docker compose logs --follow --tail=100

help:
	@printf '%s\n' 'make         Build and start ClaimShield' \
		'make setup   Start the isolated judge demo with three prefilled logins' \
		'make stop    Stop the services and keep your data' \
		'make status  Show service status' \
		'make logs    Follow service logs (Ctrl+C to exit)'

DEMO_COMPOSE = docker compose --project-name claimshield-judges --env-file .env.judges -f compose.yaml -f compose.demo.yaml

.PHONY: setup demo-stop
setup: .env.judges
	$(DEMO_COMPOSE) up --build --detach --wait
	$(DEMO_COMPOSE) exec -T api python -m claimshield.portal.demo
	@address=$$($(DEMO_COMPOSE) port web 3000) && printf '\nOpen http://%s and choose a demo role to sign in.\n' "$$address"

.env.judges:
	@umask 077; python3 -c 'import secrets; from pathlib import Path; keys = ("POSTGRES_PASSWORD", "DEMO_ADMIN_PASSWORD", "DEMO_INVESTIGATOR_PASSWORD", "DEMO_CUSTOMER_PASSWORD"); content = "".join(k + "=" + secrets.token_hex(20) + "\n" for k in keys); Path(".env.judges").open("x").write(content + "PORTAL_PORT=3001\nAPI_PORT=8001\n")'

demo-stop: .env.judges
	$(DEMO_COMPOSE) stop
