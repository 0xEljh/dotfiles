{ config, ... }:

let
  mkProxyHost = port: {
    enableACME = true;
    forceSSL = true;
    locations."/" = {
      proxyPass = "http://127.0.0.1:${toString port}";
      proxyWebsockets = true;
    };
  };

  mkMcpProxyHost = port: {
    enableACME = true;
    forceSSL = true;
    locations = {
      "= /mcp".extraConfig = "return 307 /mcp/;";
      "/mcp/" = {
        proxyPass = "http://127.0.0.1:${toString port}";
        extraConfig = ''
          limit_req zone=mcp burst=20 nodelay;
          proxy_buffering off;
          proxy_cache off;
          proxy_read_timeout 1h;
          proxy_send_timeout 1h;
        '';
      };
      "/".extraConfig = "return 404;";
    };
  };

  mkRedirectHost = canonicalHost: {
    enableACME = true;
    forceSSL = true;
    globalRedirect = canonicalHost;
  };

  adventureHost = {
    enableACME = true;
    forceSSL = true;
    root = "/srv/www/adventure/current";
    locations."/" = {
      tryFiles = "$uri $uri/ =404";
      extraConfig = ''
        add_header Cache-Control "no-cache";
      '';
    };
  };
in
{
  services.nginx = {
    enable = true;
    # Leave the tailnet addresses to Tailscale Serve, regardless of boot order.
    defaultListenAddresses = [
      (builtins.head config.networking.interfaces.eth0.ipv4.addresses).address
      "127.0.0.1"
    ];
    recommendedGzipSettings = true;
    recommendedOptimisation = true;
    recommendedProxySettings = true;
    recommendedTlsSettings = true;

    # A phone normally sends only a handful of webhook events per day.
    appendHttpConfig = ''
      limit_req_zone $binary_remote_addr zone=hooks:1m rate=10r/s;
      limit_req_zone $binary_remote_addr zone=mcp:1m rate=2r/s;
    '';

    virtualHosts = {
      # dev-3000-auth-init supplies the runtime password file from SOPS.
      "dev-3000.0xeljh.com" = (mkProxyHost 3000) // {
        basicAuthFile = "/run/dev-3000-auth/current/htpasswd";
      };
      "dev-3001.0xeljh.com" = mkProxyHost 3001;
      "dev-5173.0xeljh.com" = mkProxyHost 5173;
      "dev-8000.0xeljh.com" = mkProxyHost 8000;
      "dev-19000.0xeljh.com" = mkProxyHost 19000;

      # ChatGPT developer-mode connector URL: https://arxiv-mcp.0xeljh.com/mcp
      "arxiv-mcp.0xeljh.com" = mkMcpProxyHost 18003;

      # Sleep as Android cannot set headers, so the URL contains the auth token.
      # Use the app's redacted journal for request diagnostics.
      "hooks.0xeljh.com" = {
        enableACME = true;
        forceSSL = true;
        extraConfig = "access_log off;";
        locations."/" = {
          proxyPass = "http://127.0.0.1:8830";
          extraConfig = "limit_req zone=hooks burst=20 nodelay;";
        };
      };

      "0xeljh.com" = mkProxyHost 3005;
      "www.0xeljh.com" = mkRedirectHost "0xeljh.com";

      "adventure.0xeljh.com" = adventureHost;
      "adventure.lurkoor.com" = adventureHost;

      "teathegathering.com" = mkProxyHost 3006;
      "www.teathegathering.com" = mkRedirectHost "teathegathering.com";

      "vamptutor.com" = mkProxyHost 3007;
      "www.vamptutor.com" = mkRedirectHost "vamptutor.com";
      "binderapi.vamptutor.com" = mkProxyHost 38127;
    };
  };

  systemd.services.nginx = {
    after = [ "network-addresses-eth0.service" "dev-3000-auth-init.service" ];
    wants = [ "dev-3000-auth-init.service" ];
  };

  networking.firewall.allowedTCPPorts = [ 80 443 ];
}
