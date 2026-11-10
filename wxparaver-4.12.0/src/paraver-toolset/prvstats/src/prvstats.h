/*****************************************************************************\
 *                        ANALYSIS PERFORMANCE TOOLS                         *
 *                          paraver-toolset::prvstats                        *
 *              Paraver Trace Visualization and Analysis Tool                *
 *****************************************************************************
 *     ___     This library is free software; you can redistribute it and/or *
 *    /  __         modify it under the terms of the GNU LGPL as published   *
 *   /  /  _____    by the Free Software Foundation; either version 2.1      *
 *  /  /  /     \   of the License, or (at your option) any later version.   *
 * (  (  ( B S C )                                                           *
 *  \  \  \_____/   This library is distributed in hope that it will be      *
 *   \  \__         useful but WITHOUT ANY WARRANTY; without even the        *
 *    \___          implied warranty of MERCHANTABILITY or FITNESS FOR A     *
 *                  PARTICULAR PURPOSE. See the GNU LGPL for more details.   *
 *                                                                           *
 * You should have received a copy of the GNU Lesser General Public License  *
 * along with this library; if not, write to the Free Software Foundation,   *
 * Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA          *
 * The GNU LEsser General Public License is contained in the file COPYING.   *
 *                                 ---------                                 *
 *   Barcelona Supercomputing Center - Centro Nacional de Supercomputacion   *
\*****************************************************************************/

#pragma once

#include <array>
#include <stack>
#include <string>
#include <vector>

struct call_info
{
    call_info( unsigned long long whichType,
               unsigned long long whichValue,
               unsigned long long whichIniTime,
               unsigned long long whichTime,
               bool whichInCall,
               unsigned long long whichNum )
      : type( whichType ), value( whichValue ), ini_time( whichIniTime ), time( whichTime ), in_call( whichInCall ), num( whichNum )
    {
    }
    unsigned long long type;
    unsigned long long value;
    unsigned long long ini_time;
    unsigned long long time;
    bool in_call;
    unsigned long long num;
};


struct comm_info
{
    comm_info( int whichiTaskRcv, int whichSize, int whichNumComm ) : task_rcv( whichiTaskRcv ), size( whichSize ), num_comm( whichNumComm )
    {
    }
    int task_rcv;
    int size;
    int num_comm;
};


struct thread_info
{
    thread_info( int whichAppl, int whichTask, int whichThread ) : appl( whichAppl ), task( whichTask ), thread( whichThread )
    {
    }
    int appl;
    int task;
    int thread;
    unsigned long long running_time = 0;
    unsigned long long total_time   = 0;
    std::vector< call_info > calls;
    std::stack< size_t > stack;
    std::vector< comm_info > comm_counter;
};


struct pcf_label
{
    pcf_label( unsigned long long whichId, const std::string &whichName ) : id( whichId ), name( whichName )
    {
    }
    unsigned long long id;
    std::string name;
};


struct type
{
    type( unsigned long long whichId, const std::string &whichName ) : id( whichId ), name( whichName )
    {
    }
    unsigned long long id;
    std::string name;
    std::vector< pcf_label > values;
};

#define MAX_BURST_CLASS 16

struct histo_bursts
{
    unsigned long long total_run_time = 0;
    std::array< unsigned long long, MAX_BURST_CLASS > burst_class;
    std::array< unsigned long long, MAX_BURST_CLASS > n_burst_class;

    /* 0 < x <= 1 us */
    /* 1 us < x <= 5 us */
    /* 5 us < x <= 10 us */
    /* 10 us < x <= 50 us */
    /* 50 us < x <= 100 us */
    /* 100 us < x <= 500 us */
    /* 500 us < x <= 1 ms */
    /* 1 ms < x <= 5 ms */
    /* 5 ms < x <= 10 ms */
    /* 10 ms < x <= 50 ms */
    /* 50 ms < x <= 100 ms */
    /* 100 ms < x <= 500 ms */
    /* 500 ms < x <= 1 s */
    /* 1 s < x <= 5 s */
    /* 5 s < x <= 10 s */
    /* 10 s < x */
};

#define MAX_COMMS_CLASS 8

struct histo_comms
{
    unsigned long long total_bytes_send = 0;

    std::array< unsigned long long, MAX_COMMS_CLASS > comms_class;
    std::array< unsigned long long, MAX_COMMS_CLASS > n_comms_class;

    /* <= 10 bytes */
    /* 10 b < x <= 100 b */
    /* 100 b < x <= 1Kb */
    /* 1 Kb < x <= 10 Kb */
    /* 100 Kb < x <= 100 Kb */
    /* 100 Kb < x <= 1 Mb */
    /* 1 Mb < x <= 10 Mb */
    /* 10 Mb < x */
};
