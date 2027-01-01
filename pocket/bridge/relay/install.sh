#!/bin/bash
set -euo pipefail
umask 077
d=$1 mode=$2 port=$3 zone=$4 exe=$5
die(){ printf 'Setup stopped. %s\n' "$*" >&2; exit 1; }
[[ -d /run/systemd/system && -r /etc/os-release ]] || die 'A running systemd host is required.'
. /etc/os-release
[[ $ID == fedora && ! -e /run/ostree-booted ]] || die 'This installer targets standard Fedora Server.'
if [[ $VERSION_ID == 38 ]]; then echo 'Fedora 38 is unsupported. Move to a maintained Fedora release.'; fi
command -v systemctl >/dev/null || die 'Missing systemctl.'
base=/opt/pocketbridge
state=/var/lib/pocketbridge
etc=/etc/pocketbridge
unit=/etc/systemd/system/pocketbridge.service
for p in "$state" "$base" "$etc" "$unit" "$base/pocketbridge" "$base/pocketbridge.new" "$etc/server.json" "$etc/.initial-setup" /var/backups/pocketbridge;do
 [[ ! -L $p ]] || die 'Unexpected link in the installation path.'
done
if [[ $mode == new ]];then
 if systemctl cat pocketbridge.service >/dev/null 2>&1;then die 'An unmanaged service already exists.';fi
 "$exe" preflight "$port" || die 'That port is already in use. Select an available port.'
fi
if [[ $mode == migrate ]]; then
 [[ -f $unit && -f /etc/systemd/system/pocketbridge-https.service ]] || die 'Cannot identify the 0.2 services.'
 grep -Fq 'relay:create_app()' "$unit" || die 'Unrecognized existing service.'
 grep -Fq '/etc/nginx/pocketbridge-private.conf' /etc/systemd/system/pocketbridge-https.service || die 'Unrecognized existing HTTPS service.'
fi
if [[ $mode == update ]];then
 [[ -f $unit && -x $base/pocketbridge ]] && grep -Fq 'ExecStart=/opt/pocketbridge/pocketbridge serve' "$unit" || die 'The service is incomplete. Inspect the previous installation.'
fi
if [[ $zone != skip ]];then
 if ! command -v firewall-cmd >/dev/null || ! firewall-cmd --state >/dev/null 2>&1;then
  echo "firewalld is inactive. Check upstream TCP $port manually.";zone=skip
 else
  if [[ $zone == auto ]];then
   dev=$(ip -4 route show default | awk '$1=="default"{for(i=1;i<NF;i++)if($i=="dev")print $(i+1)}'|sort -u)
   [[ $dev =~ ^[A-Za-z0-9_.-]+$ ]] || die 'No unique external interface. Choose a firewall zone or skip that step.'
   zone=$(firewall-cmd --get-zone-of-interface="$dev" 2>/dev/null || :)
   if [[ -z $zone || $zone == "no zone" ]];then zone=$(firewall-cmd --get-default-zone);fi
  fi
  firewall-cmd --zone="$zone" --list-ports >/dev/null && firewall-cmd --permanent --zone="$zone" --list-ports >/dev/null || die 'Invalid firewall zone.'
 fi
fi
if ! id pocketbridge >/dev/null 2>&1; then
 useradd --system --user-group --home-dir "$state" --no-create-home --shell /usr/sbin/nologin pocketbridge
fi
[[ $(id -u pocketbridge) != 0 && $(id -gn pocketbridge) == pocketbridge ]] || die 'Unexpected service user.'
install -d -m 0755 "$base"
install -d -m 0700 "$etc" /var/backups/pocketbridge
save=$(mktemp -d /var/backups/pocketbridge/setup-XXXXXXXX)
echo "Backup folder $save"
printf '%s\n' "$mode" >"$save/mode"
if [[ -f $unit ]];then cp -p "$unit" "$save/pocketbridge.service"; fi
if [[ -f $base/pocketbridge ]];then cp -p "$base/pocketbridge" "$save/previous";fi
if [[ -f $etc/server.json ]];then cp -p "$etc/server.json" "$save/config";fi
if [[ $mode == migrate ]];then
 mkdir "$save/legacy"
 cp -p /etc/systemd/system/pocketbridge-{https.service,prune.timer,prune.service} \
       /etc/nginx/pocketbridge-private.conf /etc/nginx/pocketbridge-tls/{tls.crt,tls.key} \
       "$etc"/{relay.env,port,ca.pem} "$save/legacy/"
fi
units=(pocketbridge.service)
if [[ $mode == migrate ]];then units+=(pocketbridge-https.service pocketbridge-prune.timer pocketbridge-prune.service);fi
for u in "${units[@]}";do
 if systemctl is-active --quiet "$u";then touch "$save/$u.active";fi
 if systemctl is-enabled --quiet "$u" 2>/dev/null;then touch "$save/$u.enabled";fi
done
relabel(){ if command -v restorecon >/dev/null;then restorecon "$base" "$base/pocketbridge" "$etc" "$etc/server.json" "$unit";fi; }
installed=0
rollback(){
 rc=$?
 trap - EXIT INT TERM HUP
 set +e
 if ((rc!=0));then
  echo 'Restoring the previous service configuration.'
  if ((installed));then
   systemctl stop pocketbridge.service
   if [[ $mode != new ]];then
    cp -pf "$save/pocketbridge.service" "$unit"
    if [[ -f $save/previous ]];then cp -pf "$save/previous" "$base/pocketbridge";else rm -f "$base/pocketbridge";fi
    if [[ -f $save/config ]];then cp -pf "$save/config" "$etc/server.json";else rm -f "$etc/server.json";fi
    relabel 2>/dev/null
   else
    # Preserve the original identity and any new state for a retry with exactly this profile.
    systemctl disable pocketbridge.service
   fi
   systemctl daemon-reload
  fi
  for u in "${units[@]}";do
   if [[ -f $save/$u.enabled ]];then systemctl enable "$u";elif [[ $u != pocketbridge-prune.service ]];then systemctl disable "$u";fi
   if [[ -f $save/$u.active ]];then systemctl start "$u";fi
  done
  echo "Inspect $save and systemctl status pocketbridge if recovery needs attention."
 fi
 exit "$rc"
}
trap rollback EXIT
trap 'exit 1' INT TERM HUP
if [[ $mode == migrate ]];then
 echo 'Stopping the dedicated legacy listener and timer.'
 systemctl stop pocketbridge-prune.timer pocketbridge-prune.service pocketbridge-https.service
fi
if [[ $mode != new ]];then
 systemctl stop pocketbridge.service
 for f in inbox.sqlite inbox.sqlite-wal inbox.sqlite-shm;do
  if [[ -e $state/$f ]];then
   [[ -f $state/$f && ! -L $state/$f ]] || die 'Unexpected database file.'
   cp -p --no-dereference "$state/$f" "$save/"
  fi
 done
fi
echo 'Installing standalone relay and systemd service.'
installed=1
install -m 0755 "$exe" "$base/pocketbridge.new"
mv -Tf "$base/pocketbridge.new" "$base/pocketbridge"
install -m 0644 "$d/service" "$unit"
install -m 0600 "$d/config" "$etc/server.json"
if [[ $mode == new ]];then touch "$etc/.initial-setup";fi
relabel
systemctl daemon-reload
systemctl enable --now pocketbridge.service
ok=0
for i in {1..15};do
 if "$base/pocketbridge" check >"$d/status" 2>&1;then ok=1;break;fi
 sleep 1
done
if (( !ok ));then cat "$d/status";die 'Local HTTPS check failed. Inspect journalctl -u pocketbridge.';fi
cat "$d/status"
rm -f "$etc/.initial-setup"
if [[ $mode == migrate ]];then systemctl disable pocketbridge-https.service pocketbridge-prune.timer;fi
trap - EXIT INT TERM HUP
if [[ $zone != skip ]];then
 echo "Opening only $port/tcp in firewalld zone $zone."
 for flag in runtime permanent;do
  opts=(--zone="$zone")
  if [[ $flag == permanent ]];then opts+=(--permanent);fi
  firewall-cmd "${opts[@]}" --query-port="$port/tcp" >/dev/null || firewall-cmd "${opts[@]}" --add-port="$port/tcp" || die 'Service running. Firewall update failed. Retry with this same profile.'
 done
fi
echo "Pocket Bridge ready on TCP $port ($mode)."
