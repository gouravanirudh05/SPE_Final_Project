# role: jenkins
Builds the Jenkins image (`compose/jenkins/Dockerfile`), starts Jenkins (JCasC) and the ngrok
webhook tunnel after Vault is seeded, waits for the `zt-gate-heal` job, and triggers the first
build (needed before "GitHub hook trigger for GITScm polling" fires). Tags: `jenkins`.
