# role: filebeat
Applies the Filebeat DaemonSet (`k8s/filebeat.yaml.j2`, kube-system) that ships container
logs from `prod`, `kyverno`, `trivy-system` to Logstash at `host_ip:5044`, enriched with
Kubernetes metadata. Tags: `filebeat`.
