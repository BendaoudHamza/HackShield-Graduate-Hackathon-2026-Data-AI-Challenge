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
		'make stop    Stop the services and keep your data' \
		'make status  Show service status' \
		'make logs    Follow service logs (Ctrl+C to exit)'
