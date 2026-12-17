#!/bin/bash

declare -r partition_init=true

declare -r fs_root='rootfs'
declare -r fs_data='data'
declare -r fs_logs='logs'
declare -r fs_apps='apps'
declare -r fs_sub='sub'

declare -ar volumes=( $fs_root $fs_data $fs_logs $fs_apps $fs_sub )
declare -Ar volume_mounts=( [$fs_root]='/' [$fs_data]='/mnt/data/' [$fs_logs]='/mnt/logs/' [$fs_apps]='/AtlasIED/' [$fs_sub]='/mnt/sub/' )
declare -Ar volume_min_sizes=( [$fs_root]=719 [$fs_data]=109 [$fs_logs]=85 [$fs_apps]=373 [$fs_sub]=561 )

##################################################################
# Purpose: Gets the UBI mtd info in the expected format
# Arguments:
#   $1 -> MTD Id of data to return
# Return: MTD device data
##################################################################
function get_mtd_info()
{
    echo "$( ubinfo -d ${1} )"
}

##################################################################
# Purpose: Parses the UBI total logical eraseblocks
# Arguments:
#   $1 -> results of get_mtd_info()
# Return: total logical erase blocks (ex 800)
##################################################################
function parse_mtd_leb()
{
    echo "$( echo "${1}" | awk '/^Total amount of logical eraseblocks/ {print $6}' )"
}

##################################################################
# Purpose: Gets the UBI total logical eraseblocks for an MTD id
# Arguments:
#   $1 -> MTD Id
# Return: total logical erase blocks (ex 800)
##################################################################
function get_mtd_leb()
{
    local info=$( get_mtd_info ${1} )
    echo "$( parse_mtd_leb "${info}" )"
}

##################################################################
# Purpose: Parses total bad physical erase blocks
# Arguments:
#   $1 -> results of get_mtd_info()
# Return: total physical erase blocks (ex 1)
##################################################################
function parse_mtd_bad_peb()
{
    echo "$( echo "${1}" | awk '/^Count of bad physical eraseblocks/ {print $6}' )"
}

##################################################################
# Purpose: Gets total bad physical erase blocks
# Arguments:
#   $1 -> MTD Id
# Return: total physical erase blocks (ex 1)
##################################################################
function get_mtd_bad_peb()
{
    local info=$( get_mtd_info ${1} )
    echo "$( parse_mtd_bad_peb "${info}" )"
}

##################################################################
# Purpose: Return total bad physical erase block
# Arguments: none
# Return: number of bad blocks
##################################################################
function get_total_mtd_bad_peb()
{
    local -i blocks

    for ((i=0;i<5;i+=1)); do
        blocks+=$(get_mtd_bad_peb ${i})
    done

    echo $blocks
}

##################################################################
# Purpose: Gets the UBI volume info in the expected format
# Arguments:
#   $1 -> MTD Id of data to return
# Return: Volume data
##################################################################
function get_volume_info()
{
    echo "$( ubinfo -d ${1} -N ${volumes[$1]} )"
}

##################################################################
# Purpose: Gets size of volume in logical eraseblocks
# Arguments:
#   $1 -> results of get_volume_info()
# Return: volume size in logical erase blocks (ex 756)
##################################################################
function get_volume_leb()
{
    echo "$( echo "$1" | awk '/^Size/ {print $2}' )"
}

##################################################################
# Purpose: Return true if volume meets minimum size
# Arguments:
#   $1 -> volume id
# Return: True or False
##################################################################
function volume_min_size()
{
    local info=$( get_volume_info ${1} )
    local vol="${volumes[$1]}"
    [ "$( get_volume_leb "${info}" )" -gt "${volume_min_sizes[$vol]}" ] && return $TRUE || return $FALSE
}

##################################################################
# Purpose: Test that all volumes meet minimum size
# Arguments: none
# Return: true or false
##################################################################
function volumes_min_size()
{
    local success=true
    local volumes=""

    # verify all volumes [0-4]
    for ((i=0;i<5;i+=1)); do
        volume_min_size ${i} || success=false && volumes+="${i},"
    done

    if [[ $success == false ]]; then
        logerr "Part: ${volumes::-1}} are too small!"
    fi

    echo $success
}

