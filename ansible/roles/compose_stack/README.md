# role: compose_stack
Brings up `compose/docker-compose.yml` (Elasticsearch, Logstash, Kibana; later Vault,
Jenkins, tools) with `community.docker.docker_compose_v2`, waits for health checks,
installs the `spe-*` index template, and runs `elk/kibana/import.sh`. Tags: `compose_stack`.
