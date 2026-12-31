{ config, lib, pkgs, ... }:

# WSL2 keeps the Linux page cache resident in the VM, and Windows counts it as
# vmmemWSL memory that it cannot use. WSL's built-in `autoMemoryReclaim` only
# runs once the VM has been idle for a long time, which a machine running
# agents and servers rarely is, so the cache can grow to the full VM limit.
#
# This timer drops the cache whenever it grows past a size limit. A full drop
# is used instead of targeted cgroup `memory.reclaim` because only a full drop
# frees memory in blocks large enough for WSL to return to Windows: measured on
# WSL 2.6.3, reclaiming ~6 GiB of cache shrank vmmemWSL by ~2 GiB, while a
# full drop shrank it by ~15 GiB within 20 seconds.
#
# Program memory is never touched, so programs can still grow to the VM's
# `memory=` allowance in .wslconfig. Stop the timer to pause trimming:
#   sudo systemctl stop wsl-page-cache-trim.timer
let
  cfg = config.services.wslPageCacheTrim;
  awk = "${pkgs.gawk}/bin/awk";
  # tmpfs and shared memory are counted in Cached but cannot be dropped.
  droppableKiB = ''${awk} '/^Cached:/ { c = $2 } /^Shmem:/ { s = $2 } END { print c - s }' /proc/meminfo'';
  trim = pkgs.writeShellScript "wsl-page-cache-trim" ''
    set -eu
    before_kib=$(${droppableKiB})
    limit_kib=$(( ${toString cfg.maxCacheGiB} * 1024 * 1024 ))
    if [ "$before_kib" -le "$limit_kib" ]; then
      exit 0
    fi
    echo 3 > /proc/sys/vm/drop_caches
    # Compaction merges free pages into blocks WSL can hand back to Windows.
    echo 1 > /proc/sys/vm/compact_memory
    after_kib=$(${droppableKiB})
    echo "Dropped page cache from $(( before_kib / 1024 )) MiB to $(( after_kib / 1024 )) MiB (limit ${toString cfg.maxCacheGiB} GiB)"
  '';
in
{
  options.services.wslPageCacheTrim = {
    enable = lib.mkEnableOption "dropping the WSL page cache when it exceeds a size limit" // {
      default = true;
    };
    maxCacheGiB = lib.mkOption {
      type = lib.types.ints.positive;
      default = 8;
      description = "Drop the page cache once droppable cache exceeds this many GiB.";
    };
    interval = lib.mkOption {
      type = lib.types.str;
      default = "2min";
      description = "How often to check the cache size, as a systemd time span.";
    };
  };

  config = lib.mkIf cfg.enable {
    systemd.services.wsl-page-cache-trim = {
      description = "Drop the page cache when it exceeds ${toString cfg.maxCacheGiB} GiB";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = trim;
      };
    };

    systemd.timers.wsl-page-cache-trim = {
      description = "Check the WSL page cache size every ${cfg.interval}";
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = cfg.interval;
        OnUnitActiveSec = cfg.interval;
        AccuracySec = "15s";
      };
    };
  };
}
