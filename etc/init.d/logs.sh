#!/bin/sh
### BEGIN INIT INFO
# Provides:             logs
# Required-Start:
# Required-Stop:
# Default-Start:        S
# Default-Stop:
### END INIT INFO

# initial LCD signal strength
dwt mem_clrbits 0x5200130 0xFC
dwt mem_setbits 0x5200130 0x1C

CONFIG=/mnt/data/remotelogging.conf
if [ ! -f $CONFIG ]; then
	echo "false null 0" > $CONFIG
fi

# For workaround solve to execute log daemon here due to read-only file system
while read -r enable server port; do
	if [ "$enable" == "true" ]; then
		/sbin/syslogd -R $server:$port -L -n -O /mnt/logs/messages -s 1024 -b 8 &
	else
		/sbin/syslogd -n -O /mnt/logs/messages -s 1024 -b 8 &
	fi
	/sbin/klogd -n &
done < $CONFIG

if [ -f /etc/init.d/logs-backup.sh ]; then
	echo "Execute system logs backup"
	/etc/init.d/logs-backup.sh &
fi

