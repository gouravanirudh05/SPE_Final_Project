# AppRole "jenkins": read-only access to what the pipeline needs (Handout Appendix D).
path "secret/data/zt/dockerhub"      { capabilities = ["read"] }
path "secret/data/zt/github-jenkins" { capabilities = ["read"] }
path "secret/data/zt/cosign"         { capabilities = ["read"] }
