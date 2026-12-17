#!/bin/bash

# REQUIRES bash 4.3

declare -r unknown=-1
declare -r root_perms=744
declare -A config_items
declare -r max_bad_storage_blocks=40
declare -r init_startup_timout=10
declare -r process_verification_timout=10

##################################################################
# Global directory & file locations
##################################################################
declare -r APPS_DIR='/AtlasIED'
declare -r DATA_DIR='/mnt/data'
declare -r SUB_DIR='/mnt/sub'

declare -r init="${APPS_DIR}/startup.sh"
declare -r env_vars="${APPS_DIR}/setenv.sh"
declare -r dhcp_options="${APPS_DIR}/dhcp_options"
declare -r conf_legacy="${APPS_DIR}/config.xml"
declare -r conf="${APPS_DIR}/config.json"
declare -r scripts_dir="${APPS_DIR}/scripting"
declare -r pid_dir="${APPS_DIR}/pid"
declare -r http_conf="${DATA_DIR}/mini_httpd.conf"
# End locations
##################################################################

##################################################################
# IDs for enumerating applications
##################################################################

declare -r spkrmon='speakermon'
declare -r http='mini_httpd'
declare -r dhcp='udhcpc'
declare -r ftp='ftp'
declare -r oracle="${APPS_DIR}/Oracle"

declare -ar all_apps=( $spkrmon $http $ftp )

# End IDs
##################################################################

##################################################################
# Application details
##################################################################
declare -Ar app_paths=( [$http]="/usr/bin/mini_httpd" [$ftp]="/usr/bin/tcpsvd" [$dhcp]="/sbin/udhcpc")
declare -Ar auto_start_apps=( [$spkrmon]=true [$http]=true)
declare -Ar args=( [$http]="-C ${http_conf}" [$ftp]="-vE 0.0.0.0 21 ftpd -w /" [$dhcp]="-R -b -i eth0 -O 66 -O 72 -O 150" )
declare -Ar kill_switch=( [$spkrmon]='INT' [$http]='-INT' [$ftp]='-INT' [$dhcp]='-INT')
declare -Ar nice_switch=( )

# End Application details
##################################################################

##################################################################
# Purpose: send message to syslog
# Arguments:
#   $1 -> message to be logged
# Return: none
##################################################################
log ()
{
    logger -st 'Startup' "ATLASIED -- ${1}"
}

##################################################################
# Purpose: send error message to syslog
# Arguments:
#   $1 -> message to be logged
# Return: none
##################################################################
logerr ()
{
    logger -p 'user.err' -st 'Startup' "ATLASIED -- ${1}"
}

##################################################################
# Purpose: transform given text to lower case
# Arguments:
#   $1 -> text
# Return: lowercase version of $1
##################################################################
to_lower()
{
	echo "$1" | awk '{print tolower($0)}'
}

##################################################################
# Purpose: transform given text to upper case
# Arguments:
#   $1 -> text
# Return: uppercase version of $1
##################################################################
to_upper()
{
	echo "$1" | awk '{print toupper($0)}'
}

##################################################################
# Purpose: tests that a library is loaded
# Arguments:
#   $1 -> text
# Return: "true" or "false"
##################################################################
is_loaded()
{
    local key="${1}_init"
    [[ "${!key}" == true ]] && echo true || echo false
}

##################################################################
# Purpose: converts hex byte to decimal
# Arguments:
#   $1 -> hex byte
# Return: integer
##################################################################
hex_to_decimal()
{
    printf "%d" 0x${1}
}

##################################################################
# Purpose: converts hex to ip list
# Arguments:
#   $1 -> hex list
# Return: array of ip addresses or empty string
##################################################################
hex_ip_list()
{
    local -a ips
    local -a ip
    local -i octect=0

    for (( i=0; i<${#1}; i=i+2 )); do

        ip[$octect]=$(hex_to_decimal ${1:$i:2})

        if (( ($octect + 1) % 4  == 0 )); then
            ips[${#ips[@]}]="${ip[0]}.${ip[1]}.${ip[2]}.${ip[3]}"
            octect=0
        else
            octect+=1
        fi

    done

    echo "${ips[@]}"
}

##################################################################
# Purpose: gets IP for option 150 in dhcp_options
# Arguments:
#   $1 -> contents of dhcp_options
# Return: ip address or empty string
##################################################################
opt66()
{
    local opt66_match="tftp.([0-9\.]*)"
    [[ $1 =~ $opt66_match ]] && echo "${BASH_REMATCH[1]}" || echo ""
}

##################################################################
# Purpose: gets list of IPs for option 72 in dhcp_options
# Arguments:
#   $1 -> contents of dhcp_options
# Return: array of ip addresses or empty string
##################################################################
opt72()
{
    local opt72_match="opt72.([0-9A-Za-z]*)"
    [[ $1 =~ $opt72_match ]] && echo "${BASH_REMATCH[1]}" || echo ""
}

##################################################################
# Purpose: gets list of IPs for option 150 in dhcp_options
# Arguments:
#   $1 -> contents of dhcp_options
# Return: array of ip addresses or empty string
##################################################################
opt150()
{
    local opt150_match="opt150.([0-9A-Za-z]*)"
    [[ $1 =~ $opt150_match ]] && echo "${BASH_REMATCH[1]}" || echo ""
}

##################################################################
# Purpose: gets pid file location
# Arguments:
#   $1 -> app name
# Return: pid file location
##################################################################
pid_file_path()
{
    echo "${pid_dir}/${1}.pid"
}

##################################################################
# Purpose: loads all libraries in the SCRIPTS directory
# Arguments: none
# Return: none
##################################################################
init_libs() {
    # If scripts directory doesn't exist, create it. Source all shell libraries. 
    [ -d $scripts_dir ] || install -m $root_perms -dD $scripts_dir
    if [ -w $scripts_dir ]; then
        for file in $scripts_dir/*.sh; do

            local name=$( basename "${file}" ".sh" )
            local key="${name}_lib"
            local msg="Script library loaded - $(to_upper ${name})"
            local errmsg="Script library failed - $(to_upper ${name})"

            if [ -r $file ]; then
                . $file
                # verify script loaded based on key [upper(filename)_LIB]
                [[ $(is_loaded $name) == true ]] && log "$msg" || logerr "$errmsg"
            else
                logerr "Script library ${name} cannot be read!"
            fi
        done
    fi
}

##################################################################
# Purpose: attempts to translate arg to known value
# Arguments:
#   $1 -> arg to translate
# Return: normalized value if found or lower case of given arg
##################################################################
translate()
{
	local target="$(to_lower $1)"
	case "$target" in
        *speakermon*) echo "${spkrmon}" ;;
		*http*|*web*) echo "${http}" ;;
        esac
}

##################################################################
# Purpose: read config item value
# Arguments:
#   $1 -> node to read (ex 'Network'|'Relay')
#   $1 -> item id to fetch
# Return: requested value or "" if none
##################################################################
config_item()
{
    echo $(xmllint --xpath "//IPModuleConfiguration/${1}/ConfigItem[@ID=${2}]/Value/text()" "$conf_legacy")
}

##################################################################
# Purpose: read config file and add config items to array
# Arguments: none
# Return: none
##################################################################
read_config()
{
    if [ -e $oracle ]; then
        if [ -e $conf ]; then
            config=$conf
        else
            if [ -e $conf_legacy ]; then
                config=$conf_legacy
            else
                config='none'
            fi
        fi

        if [ $config != 'none' ]; then

            # read DHCP Mode value
            local value=$($oracle get $config Network IPAddressingMode)
            config_items[ip_mode]=$( to_lower ${value} )
        else
            logerr 'config does not exist'
        fi
    else
        if [ -e $conf_legacy ]; then
            if xmllint --noout "$conf_legacy"; then
                log 'config well formed'

                # read DHCP Mode value
                local value=$(config_item "Network" 117)
                config_items[ip_mode]=$( to_lower ${value} )
            else
                logerr 'config malformed'
            fi
        else
            logerr 'config does not exist'
        fi
    fi
}

##################################################################
# Purpose: test if array contains
# Arguments:
#   $1 -> string name of array to search (pass by reference :D)
#   $2 -> item to find
# Return: "true" or "false"
##################################################################
contains()
{
    local -n container=$1
    local contained=false
    for item in "${container[@]}"; do
        if [[ "$item" == "$2" ]]; then
            contained=true
            break
        fi
    done

    echo "$contained"
}

##################################################################
# Purpose: stop udhcp generated by system and remove pid file
# Arguments: none
# Return: none
##################################################################
stop_default_dhcp()
{
    local udhcpc_pid_file='/var/run/udhcpc.eth0.pid'
    if [ -e "$udhcpc_pid_file" ] && kill -INT $(cat "$udhcpc_pid_file"); then
        log "legacy udhcp ended"
        rm "$udhcpc_pid_file"
    fi
}

##################################################################
# Purpose: wrapper for start process to handle 'all' appropriately
# Arguments:
#   $1 -> app name || all
# Return: none
##################################################################
start() 
{    
    if [[ $(contains all_apps ${proc}) == true ]]; then
        start_process $proc
        return
    fi

    if [[ "all" == "$proc" ]]; then

        for app in "${!auto_start_apps[@]}"; do
            if [ "${auto_start_apps[$app]}" == "true" ]; then
                start_process "$app"
            fi
        done

        return
    fi

    logerr "cannot start unknown app: ${1}"
}

##################################################################
# Purpose: attempts to start a process by name
# Arguments:
#   $1 -> binary name
#   $2 -> optional: true|false fork to background (defaults to true)
# Return: none
##################################################################
start_process()
{
    local app=$1
    local pid_file=$(pid_file_path ${app})
    local process="${APPS_DIR}/${app}"

    # use default apps path or custom path found in apps_paths
    [ ${app_paths[$app]} ] && process="${app_paths[$app]}"

    # if file not exists, log and exit
    [ -e $process ] || ( logerr "$process not found" && return )

    # add needed arguments
    [[ ${args[$app]} ]] && process="$process ${args[$app]}${amper}"
    
    # if nice is needed, build that into command
    [[ ${nice_switch[$app]} ]] && process="nice ${nice_switch[$app]} ${process}"

    log "Starting ${app} with command \"${process}\""

    # start process in background and create pid file
    if [[ "$2" == false ]]; then
        $process
    else
        $process &
    fi
    echo "$!" > $pid_file
}

##################################################################
# Purpose: wrapper for stop process to handle 'all' appropriately
# Arguments:
#   $1 -> app name || all
# Return: none
##################################################################
stop()
{
    log "Stopping ${1}..."

    [[ $(contains all_apps ${1}) == true ]] && { stop_process ${1}; return; }
    
    if [[ "all" == "${proc}" ]]; then

        for app in "${!auto_start_apps[@]}"; do
            if [ "${auto_start_apps[$app]}" == "true" ]; then
                stop_process "$app"
            fi
        done

        return
    fi
    
    logerr "cannot stop unknown app: ${1}"

}

##################################################################
# Purpose: attempts to stop a process by name
# Arguments:
#   $1 -> app name
# Return: none
##################################################################
stop_process()
{
    local app=$1
    local pid_file=$(pid_file_path ${app})
    local pid

    [ -e $pid_file ] && pid=$(cat $pid_file) || { logerr "no pid file for ${app}"; return; }

    # if there is a pid file, use it to kill the process, delete it and log result
    if [ -r "$pid_file" ]; then
        if kill "${kill_switch[$app]}" "$pid" > /dev/null 2>&1; then
            rm -f "$pid_file"
            log "process ended - ${app} | pid: ${pid}"
            return
        else
            logerr "process could not be ended - ${app}"
            return
        fi
    fi
}

##################################################################
# Purpose: wrapper for verifying active process
# Arguments:
#   $1 -> app name || all
# Return: none
##################################################################
verify()
{
    
    for app in "${!auto_start_apps[@]}"; do
        if [ "${auto_start_apps[$app]}" == "true" ]; then
            verify_process "$app"
        fi
    done

    return

}

##################################################################
# Purpose: verifying given process is active
# Arguments:
#   $1 -> app name
# Return: none
##################################################################
verify_process()
{
    local app=$1
    local pid_file=$(pid_file_path ${app})
    local pid

    [ -e $pid_file ] && pid=$(cat $pid_file) || { logerr "no pid file for ${app}"; return; }

    # if there is a pid file, use it check the process
    if [ -r "$pid_file" ]; then
        if ! kill -0 "$pid" > /dev/null 2>&1; then
            rm -f "$pid_file"
            logerr "verifier -- process is not running - ${app} | pid: ${pid}"
            return
        fi
    fi
}

# require root user|init to run
if [[ "$USER" != "root" && "$USER" != "" ]]; then
    logerr "Running as ${USER}. Must be root! Exiting..."
    exit 1
fi

[ -e $env_vars ] && . $env_vars && log "environment loaded"

# this block is only run when started by init. it is assumed this is system boot
if [[ "$USER" = "" ]]; then
    init_libs #initialize all library files

    stop_default_dhcp #udhcp doesn't request all dhcp options

    # log some info about partitions
    if [[ $partition_init == true ]]; then
        bad_blocks=$(get_total_mtd_bad_peb())
        (( $bad_blocks < 40 )) && log "Partitioner -- total bad blocks: ${bad_blocks}" || logerr "Partitioner -- hard drive has failed | ${bad_blocks} are bad"
    fi

    # remove old pid files
    rm -rf ${pid_dir}/*

    read_config #load up any necessary config items

    # assume dhcp unless static is specifically set
    if [[ "${config_items[ip_mode]}" != "static" ]]; then 
        start_process "$dhcp" false
        if [ -e $dhcp_options ]; then 
            dhcp_data=$(cat $dhcp_options)

            opt66=$(opt66 "$dhcp_data")
            opt72_hex=$(opt72 "$dhcp_data")
            opt150_hex=$(opt150 "$dhcp_data")

            opt72=$(hex_ip_list ${opt72_hex})
            opt150=$(hex_ip_list ${opt150_hex})

            log "DHCP -- Opt66: ${opt66}, Opt72: {${opt72}}, Opt150: {${opt150}}"
        fi
    else
        log "Network Mode: ${config_items[ip_mode]}"
    fi

    # when run via init, create a 10 second pause
    echo "10 second delay"; 
    sleep $init_startup_timout
fi

# if args not exist, assume start command, else set action to lowercase of first arg
if (( ${#} == 0 )); then
    action="start";
else
    action="$(to_lower ${1:-start})"
    shift
fi

# if app arg doesn't exist, assume all. otherwise, run through translater
if ((${#} == 0)); then
    proc='all'
else
    proc=$(translate $1) 
    shift
fi

case "$action" in
	*help)
		echo "usage: startup.sh {start|stop|restart} {spkrmon|http|ftp|all}"
		exit 0
	;;
	stop) stop $proc;;
	start) 
        start $proc

        #if [[ "$proc" == "all" ]]; then
            #sleep $process_verification_timout
            #verify $proc
        #fi
    ;;
    restart)
        stop $proc
	    start $proc
    ;;
	*) echo "unknown command"; exit 1 ;;
esac
