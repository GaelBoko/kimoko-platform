# OpenBao server configuration for staging and production (DEPLOYMENT.md §13.2).
# Not used in development (`-dev` mode, see infra/openbao/init-dev.sh). Completed in E13/E15:
# TLS certificates, unseal ceremony (Shamir 2 of 3), application policy and token.
storage "raft" {
  path    = "/openbao/data"
  node_id = "kimoko-openbao-1"
}

listener "tcp" {
  address       = "0.0.0.0:8200"
  tls_cert_file = "/openbao/tls/tls.crt"
  tls_key_file  = "/openbao/tls/tls.key"
}

api_addr      = "https://openbao:8200"
cluster_addr  = "https://openbao:8201"
ui            = false
disable_mlock = true
