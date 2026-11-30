{ config, ... }:

let
  # Test new DNS credentials against staging to spare production rate limits.
  # Check `sudo journalctl -u acme-0xeljh-wildcard.service` before switching back;
  # browsers don't trust staging certs.
  useStaging = false;
in
{
  security.acme = {
    acceptTerms = true;
    defaults.email = "elijah@0xeljh.com";

    # A distinct name prevents staging issuance from replacing a per-vhost cert.
    certs."0xeljh-wildcard" = {
      domain = "0xeljh.com";
      extraDomainNames = [ "*.0xeljh.com" ];
      dnsProvider = "namesilo";
      environmentFile = config.sops.secrets."acme-namesilo.env".path;
      # The host resolver can cache negative answers during DNS propagation.
      dnsResolver = "1.1.1.1:53";
      server =
        if useStaging
        then "https://acme-staging-v02.api.letsencrypt.org/directory"
        else null;
    };
  };
}
