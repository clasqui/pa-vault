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

#include "prvstats.h"

#include <algorithm>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unordered_map>

/* Buffer for reading trace records */
std::string line;

/* Execution parameters */
int rank_min, rank_max;

int rank_threads = 0, calls_exclusive_time = 0;

bool only_dat_file = false, show_comms_histo = false, show_events_histo = false, show_bursts_histo = false, show_thread_resources = false,
     show_thread_calls = false, show_comms = false;

std::string new_file_name;
std::string logfile;

/* Trace in and trace out */
std::fstream infile, outfile;

/* Pointers to the thread struct, for avoiding to much searches */
std::unordered_map< int, std::unordered_map< int, std::unordered_map< int, int > > > thread_pointer;

/* Structs */

std::vector< thread_info > threads;

std::vector< type > types;
unsigned long long trace_time;

struct histo_bursts bursts_histo;

struct histo_comms comms_histo;

std::map< unsigned long long, unsigned long long > events_histo;

struct event_types
{
    unsigned long long min_type;
    unsigned long long max_type;
    int ranged_type;
};

std::vector< event_types > allowed_types;

/* Parameters for showing percentage */
unsigned long long total_trace_size, current_readed_size;
double last_showed        = 0;
unsigned long total_iters = 0;

void print_usage( char *binary_name )
{
  printf( "\nApplication for obtaining various statistics from Paraver traces\n\n" );
  printf( "Usage:  %s < trace_in > < options > \n\n", binary_name );
  printf( "Options:\n" );
  printf( "  --help                            Display this info\n" );
  printf( "  -o < file_name >                  Generate statistics in file <file_name>.dat and \n" );
  printf( "                                    <file_name>.gnuplot. By default is generated\n" );
  printf( "                                    in file <trace_in>.dat & <trace_in>.gnuplot\n" );
  printf( "  -only_dat_file                    In conjunction with the \"-o\" flag, generates\n" );
  printf( "                                    only the data file with name <file_name>\n" );
  printf( "  -bursts_histo                     Show bursts histogram\n" );
  printf( "  -comms_histo                      Show comms histogram\n" );
  printf( "  -events_histo[:type1[-type2],...] Show events histogram, filtering types or\n" );
  printf( "                                    range of types if needed\n" );
  printf( "  -thread_calls[:type1[-type2],...] Shows statistics of the calls made by thread, \n" );
  printf( "                                    filtering by type or range of types. This\n" );
  printf( "                                    info is generated in file <trace_in>.calls.info\n" );
  printf( "  -exclusive_times                  Calculate exclusive times of routine calls\n" );
  printf( "                                    instead inclusive times\n" );
}

/* Function for parsing program parameters */
void read_args( int argc, char *argv[] )
{
  int i, new_name = 0;
  char *word, *types_allowed, *word2;

  if( argc < 3 )
  {
    print_usage( argv[ 0 ] );
    exit( 0 );
  }

  if( argv[ 1 ][ 0 ] == '-' )
  {
    printf( "\n\nERROR: First argument has to be a Paraver Trace\n\n" );
    exit( -1 );
  }

  new_file_name = strdup( argv[ 1 ] );

  i = 2;

  while( i < argc )
  {
    if( !strcmp( argv[ i ], "-o" ) )
    {
      new_name      = 1;
      new_file_name = strdup( argv[ i + 1 ] );
      i += 2;
      continue;
    }

    if( !strcmp( argv[ i ], "-only_dat_file" ) )
    {
      only_dat_file = true;
      ++i;
      continue;
    }

    if( !strcmp( argv[ i ], "-task_comms" ) )
    {
      show_comms = true;
      ++i;
      continue;
    }

    if( !strcmp( argv[ i ], "-bursts_histo" ) )
    {
      show_bursts_histo = true;
      ++i;
      continue;
    }

    if( !strcmp( argv[ i ], "-comms_histo" ) )
    {
      show_comms_histo = true;
      ++i;
      continue;
    }

    if( !strcmp( argv[ i ], "-thread_cpus" ) )
    {
      show_thread_resources = true;
      ++i;
      continue;
    }

    if( strstr( argv[ i ], "-thread_calls" ) || strstr( argv[ i ], "-events_histo" ) )
    {
      if( strstr( argv[ i ], "-thread_calls" ) )
      {
        show_thread_calls = true;
        logfile           = argv[ 1 ];
        logfile.erase( logfile.length() - 4, 4 );
        logfile.append( ".calls.info" );
      }
      else
        show_events_histo = true;

      word = strtok( argv[ i ], ":" );

      if( ( types_allowed = strtok( NULL, ":" ) ) != NULL )
      {
        word = strtok( types_allowed, "," );

        do
        {
          auto &newEvent = allowed_types.emplace_back( event_types{} );
          if( ( word2 = strchr( word, '-' ) ) != NULL )
          {
            *word2               = '\0';
            newEvent.min_type    = atoll( word );
            newEvent.max_type    = atoll( ++word2 );
            newEvent.ranged_type = 1;
          }
          else
          {
            newEvent.min_type    = atoll( word );
            newEvent.ranged_type = 0;
          }

        } while( ( word = strtok( NULL, "," ) ) != NULL );
      }

      ++i;

      continue;
    }

    if( !strcmp( argv[ i ], "-exclusive_times" ) )
    {
      calls_exclusive_time = 1;
      ++i;
      continue;
    }

    if( !strcmp( argv[ i ], "-tasks" ) )
    {
      rank_threads = 1;
      word         = strtok( argv[ i + 1 ], "-" );
      rank_min     = atoi( word );
      word         = strtok( NULL, "-" );
      rank_max     = atoi( word );
      i += 2;
      continue;
    }

    printf( "\n\nERROR: unknwon parameter %s\n\n", argv[ i ] );

    print_usage( argv[ 0 ] );
    exit( -1 );
  }

  if( only_dat_file && !new_name )
  {
    printf( "\n\nERROR: The flag \"-only_dat_file\" can only be specified in conjunction with the \"-o\" flag\n\n" );
    exit( 0 );
  }
}

/* For processing the Paraver header */
void proces_header( char *header )
{
  int num_comms;
  char *word;

  /* Obtaining the total trace time */
  word                       = strtok( header, ":" );
  word                       = strtok( NULL, ":" );
  word                       = strtok( NULL, ":" );
  word[ strlen( word ) - 3 ] = '\0';
  trace_time                 = atoll( word );

  word = strtok( NULL, "\n" );
  word = strrchr( word, ',' );

  /* Obtaining the number of communicators */
  line = strdup( word + 1 );

  if( line.find( ')' ) != std::string::npos )
    return;

  num_comms = std::stoi( line );

  std::string dummyComm;
  while( num_comms > 0 )
  {
    std::getline( infile, dummyComm );
    --num_comms;
  }
}


void load_pcf( char *in_pcf )
{
  std::ifstream infile;
  unsigned long long id;
  std::string word;
  int current_types[ 20 ];
  int index, fi_value, i;
  int next_type = 0;

  /* Open the files.  If NULL is returned there was an error */
  infile.open( in_pcf );
  if( !infile )
  {
    printf( "Can't open file %s\n", in_pcf );
    return;
  }

  while( !std::getline( infile, line ).eof() )
  {
    if( line == "EVENT_TYPE" )
    {
      index = 0;

      while( !std::getline( infile, line ).eof() )
      {
        if( line == "VALUES" )
        {
          while( !std::getline( infile, line ).eof() )
          {
            if( line.find( "DEFAULT" ) != std::string::npos || line.find( "STATES" ) != std::string::npos ||
                line.find( "GRADIENT" ) != std::string::npos || line.find( "EVENT_TYPE" ) != std::string::npos )
              break;

            if( !line.empty() && line[ 0 ] != '#' )
            {
              size_t firstSpacePos = line.find_first_of( ' ' );
              word                 = line.substr( 0, firstSpacePos );
              id                   = std::atoll( word.c_str() );
              word                 = line.substr( line.find_first_not_of( ' ', firstSpacePos ), std::string::npos );

              for( i = 0; i < index; ++i )
              {
                types[ current_types[ i ] ].values.emplace_back( id, word );
              }
            }
          }

          if( line.find( "DEFAULT" ) != std::string::npos || line.find( "STATES" ) != std::string::npos ||
              line.find( "GRADIENT" ) != std::string::npos )
          {
            break;
          }

          if( line == "EVENT_TYPE" )
          {
            index = 0;
          }
        }

        if( line.find( "DEFAULT" ) != std::string::npos || line.find( "STATES" ) != std::string::npos ||
            line.find( "GRADIENT" ) != std::string::npos )
        {
          break;
        }

        if( line == "EVENT_TYPE" )
          index = 0;

        if( !line.empty() && line != "EVENT_TYPE" && line[ 0 ] != '#' )
        {
          size_t firstSpacePos   = line.find_first_of( ' ' );
          std::string dummyColor = line.substr( 0, firstSpacePos );
          size_t initTypePos     = line.find_first_not_of( ' ', firstSpacePos );
          size_t secondSpacePos  = line.find_first_of( ' ', initTypePos );
          word                   = line.substr( initTypePos, secondSpacePos );
          id                     = std::atoll( word.c_str() );
          word                   = line.substr( line.find_first_not_of( ' ', secondSpacePos ), std::string::npos );

          types.emplace_back( id, word );
          current_types[ index ] = next_type;

          ++index;
          ++next_type;
        }
      }
    }
  }
}

int register_thread( int appl, int task, int thread )
{
  auto applInsertion   = thread_pointer.insert( { appl, {} } );
  auto taskInsertion   = applInsertion.first->second.insert( { task, {} } );
  auto threadInsertion = taskInsertion.first->second.insert( { thread, {} } );

  if( threadInsertion.second )
  {
    thread_info tmpThreadInfo( appl, task, thread );
    threads.push_back( tmpThreadInfo );

    thread_pointer[ appl ][ task ][ thread ] = threads.size() - 1;

    return threads.size() - 1;
  }

  return threadInsertion.first->second;
}


bool allowed_type( unsigned long long id )
{
  if( allowed_types.empty() )
    return true;

  for( auto &el : allowed_types )
  {
    if( el.ranged_type )
    {
      if( id <= el.max_type && id >= el.min_type )
      {
        return true;
      }
    }
    else if( id == el.min_type )
    {
      return true;
    }
  }

  return false;
}

void update_call_stats_exclusive( int thread_id, unsigned long long type, unsigned long long value, unsigned long long time )
{
  /* Find the last call made */
  auto in_current_call = std::find_if( threads[ thread_id ].calls.begin(),
                                       threads[ thread_id ].calls.end(),
                                       [ type ]( auto &el )
                                       {
                                         return el.type == type && el.in_call;
                                       } );

  /* Update stats of the last call made */
  if( in_current_call != threads[ thread_id ].calls.end() )
  {
    in_current_call->time += time - in_current_call->ini_time;
    in_current_call->in_call = false;
  }

  /* Find the current call made */
  auto call = std::find_if( threads[ thread_id ].calls.begin(),
                            threads[ thread_id ].calls.end(),
                            [ type, value ]( auto &el )
                            {
                              return el.type == type && el.value == value;
                            } );

  if( call != threads[ thread_id ].calls.end() )
  {
    ++call->num;
    call->ini_time = time;
    call->in_call  = true;
    return;
  }

  threads[ thread_id ].calls.emplace_back( type, value, time, 0, true, 1 );
}

void update_call_stats( int thread_id, unsigned long long type, unsigned long long value, unsigned long long time )
{
  if( value > 0 )
  {
    auto call = std::find_if( threads[ thread_id ].calls.begin(),
                              threads[ thread_id ].calls.end(),
                              [ type, value ]( auto &el )
                              {
                                return el.type == type && el.value == value;
                              } );

    if( call != threads[ thread_id ].calls.end() )
    {
      ++call->num;
      call->ini_time = time;
    }
    else
      call = threads[ thread_id ].calls.insert( threads[ thread_id ].calls.end(), { type, value, time, 0, false, 1 } );

    threads[ thread_id ].stack.push( call - threads[ thread_id ].calls.begin() );
  }
  else
  {
    auto tmpCopyStack = threads[ thread_id ].stack;
    while( !tmpCopyStack.empty() )
    {
      auto tmpCall = tmpCopyStack.top();
      tmpCopyStack.pop();
      if( threads[ thread_id ].calls[ tmpCall ].type == type )
      {
        threads[ thread_id ].calls[ tmpCall ].time += time - threads[ thread_id ].calls[ tmpCall ].ini_time;

        threads[ thread_id ].stack = tmpCopyStack;

        return;
      }
    }

    auto call = std::find_if( threads[ thread_id ].calls.begin(),
                              threads[ thread_id ].calls.end(),
                              [ type, value ]( auto &el )
                              {
                                return el.type == type && el.value == value;
                              } );

    if( call != threads[ thread_id ].calls.end() )
    {
      ++call->num;
    }
    else
    {
      threads[ thread_id ].calls.emplace_back( type, value, 0, 0, false, 1 );
    }
  }
}

void write_thread_call_stats()
{
  bool call_printed = false;
  std::string type_label, value_label;


  outfile.open( logfile, std::ios_base::out );
  if( !outfile.is_open() )
  {
    std::cout << "Error Opening Logfile File " << logfile << std::endl;
    exit( 1 );
  }

  outfile << "\n\nCALL STATS BY THREAD";

  for( auto &th : threads )
  {
    unsigned long long total_call_time = 0;

    outfile << "\n\nThread " << th.appl << ":" << th.task << ":" << th.thread;

    for( auto &call : th.calls )
    {
      /* Searching of the labels for that type and value */
      auto itType = std::find_if( types.begin(),
                                  types.end(),
                                  [ whichType = call.type ]( auto &el )
                                  {
                                    return el.id == whichType;
                                  } );
      if( itType != types.end() )
      {
        type_label = itType->name;

        auto itValue = std::find_if( itType->values.begin(),
                                     itType->values.end(),
                                     [ whichValue = call.value ]( auto &el )
                                     {
                                       return el.id == whichValue;
                                     } );
        if( itValue != itType->values.end() )
        {
          value_label = itValue->name;
        }
        else
        {
          value_label = "    " + std::to_string( call.value );
        }
        break;
      }
      else
      {
        type_label  = "    " + std::to_string( call.type );
        value_label = "    " + std::to_string( call.value );
      }

      /* Printing of the results */
      if( call.time > 0 )
      {
        total_call_time += call.time;
        outfile << std::fixed << std::setprecision( 2 ) << "\n    Type: " << type_label << "   Value: " << value_label
                << "   Num of calls: " << call.num << "  Total time: " << call.time
                << "   % over the total trace time: " << ( (double)call.time / (double)trace_time ) * 100 << "%\n";

        call_printed = true;
      }
      else
      {
        outfile << "\n    Type: " << type_label << "   Value: " << value_label << "    Num of calls: " << call.num << "\n";
        call_printed = true;
      }
    }

    if( !call_printed )
    {
      outfile << "\n    No calls!!\n";
    }

    /* Printing total call time */
    outfile << std::fixed << std::setprecision( 2 ) << "\n\n    Total call time: " << total_call_time
            << "   % over the total trace time: " << ( (double)total_call_time / (double)trace_time ) * 100 << "%\n\n";
  }
}

void inc_comm_counter( int thread_id, int task_rcv, int size )
{
  auto commIt = std::find_if( threads[ thread_id ].comm_counter.begin(),
                              threads[ thread_id ].comm_counter.end(),
                              [ task_rcv, size ]( auto &el )
                              {
                                return el.task_rcv == task_rcv && el.size == size;
                              } );

  if( commIt != threads[ thread_id ].comm_counter.end() )
  {
    ++commIt->num_comm;
  }
  else
  {
    threads[ thread_id ].comm_counter.emplace_back( task_rcv, size, 1 );
  }
}

void write_comm_stats()
{
  int i;
  struct comm_info *comm;

  outfile << "\nCOMMUNICATION STATS";

  for( auto &th : threads )
  {
    outfile << "\n\nSender " << th.appl << ":" << th.task << ":" << th.thread << "\n";

    if( th.comm_counter.empty() )
    {
      outfile << "   NO COMMS !!!\n";
    }
    else
    {
      for( auto &comm : th.comm_counter )
      {
        outfile << "  Task Receiver: " << comm.task_rcv << "\tSize: " << comm.size << "\tNum_comms: " << comm.num_comm << "\n";
      }
    }
  }
}

void ini_progress_bar( char *file_name )
{
  struct stat file_info;
  if( stat( file_name, &file_info ) < 0 )
  {
    perror( "Error calling stat" );
    exit( 1 );
  }

  total_trace_size = file_info.st_size;

  printf( "\r%s 00%%", "Processing trace" );
  fflush( stdout );

  last_showed = 0;
}

void show_progress_bar()
{
  double current_showed;

  current_readed_size = infile.tellg();
  current_showed      = ceil( ( (double)current_readed_size / (double)total_trace_size ) * 100 );

  if( last_showed != current_showed )
  {
    printf( "\r%s %2.0f%%", "Processing trace", current_showed );
    fflush( stdout );
    last_showed = current_showed;
  }

  fflush( stdout );
}

void end_progress_bar()
{
  printf( "\r%s %2.0f%%", "Processing trace", 100.0 );
  fflush( stdout );
}

void write_histos()
{
  std::ofstream fp;
  std::string histo_bursts_file, histo_comms_file, histo_events_file;

  /* Generating data burst file */
  if( show_bursts_histo )
  {
    histo_bursts_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
    histo_bursts_file += ".bursts.dat";

    fp.open( histo_bursts_file );
    if( !fp.is_open() )
    {
      std::cout << "Error: can't create file " << histo_bursts_file << std::endl;
      exit( 1 );
    }

    std::cout << "\nGenerating file " << histo_bursts_file;

    /* Dumping bursts histo */
    for( int i = 0; i < bursts_histo.n_burst_class.size(); ++i )
    {
      fp << std::fixed << std::setprecision( 2 ) << bursts_histo.n_burst_class[ i ] << "\t"
         << ( (double)bursts_histo.burst_class[ i ] / (double)bursts_histo.total_run_time ) * 100 << "\n";
    }

    fp.close();

    /* writing GNUPLOT file */
    if( !only_dat_file )
    {
      std::string gnuplot_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
      gnuplot_file += ".bursts.gnuplot";

      fp.open( gnuplot_file );
      if( !fp.is_open() )
      {
        std::cout << "Error: can't create file " << gnuplot_file << std::endl;
        exit( 1 );
      }

      std::cout << "\nGenerating file " << gnuplot_file;

      fp << "set title \"Histogram of bursts\"\n";
      fp << "set key top left\n";
      fp << "set ylabel \"Num. bursts\"\n";
      fp << "set y2label \"% of running time\"\n";
      fp << "set ytics nomirror\n";
      fp << "set y2tics\n";
      fp << "set y2range [1:100]\n";
      fp << "set xtics (\"1 us\" 0, \"10 us\" 2, \"100 us\" 4, \"1 ms\" 6, \"10 ms\" 8, \"100 ms\" 10, \"1s\" 12, \"10 s\" 14)\n";
      fp << "set offsets 2, 2, 0, 0\n";
      fp << "set style line 2 linecolor rgb \"#32CD32\"\n";
      fp << "set boxwidth 0.5 absolute\n";
      fp << "set style fill  solid 1.00 border -1\n";
      fp << "plot \'" << histo_bursts_file << "\' using 0:1 t \"num burst\" w lines, \'" << histo_bursts_file
         << "\' using 0:2 axes x1y2 ls 2 t \"% of time\" with boxes\n";
      fp << "pause -1 \"Press return to continue...\"";

      fp.close();
    }
  }

  /* Generating data comms file */
  if( show_comms_histo )
  {
    histo_comms_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
    histo_comms_file += ".comms.dat";

    fp.open( histo_comms_file );

    if( !fp.is_open() )
    {
      std::cout << "Error: can't create file " << histo_comms_file << std::endl;
      exit( 1 );
    }

    std::cout << "\nGenerating file " << histo_comms_file;

    /* Dumping comms histo */
    for( int i = 0; i < comms_histo.n_comms_class.size(); ++i )
    {
      fp << std::fixed << std::setprecision( 2 ) << comms_histo.n_comms_class[ i ] << "\t"
         << ( (double)comms_histo.comms_class[ i ] / (double)comms_histo.total_bytes_send ) * 100 << "\n";
    }

    fp.close();

    /* Generating .gnuplot file */
    if( !only_dat_file )
    {
      std::string gnuplot_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
      gnuplot_file += ".comms.gnuplot";

      fp.open( gnuplot_file );
      if( !fp.is_open() )
      {
        std::cout << "Error: can't create file " << gnuplot_file << std::endl;
        exit( 1 );
      }

      std::cout << "\nGenerating file " << gnuplot_file;

      fp << "set title \"Histogram of Communications\"\n";
      fp << "set key top left\n";
      fp << "set ylabel \"Num. comms\"\n";
      fp << "set y2label \"% of bytes sent\"\n";
      fp << "set ytics nomirror\n";
      fp << "set y2tics\n";
      fp << "set y2range [1:100]\n";
      fp << "set xtics (\"10 B\" 0, \"100 B\" 1, \"1 KB\" 2, \"10 KB\" 3, \"100 KB\" 4, \"1 MB\" 5, \"10 MB\" 6, \"> 10 MB\" 7)\n";
      fp << "set offsets 2, 2, 0, 0\n";
      fp << "set style line 2 linecolor rgb \"#32CD32\"\n";
      fp << "set boxwidth 0.5 absolute\n";
      fp << "set style fill  solid 1.00 border -1\n";
      fp << "plot \'" << histo_comms_file << "\' using 0:1 t \"num comms\" w lines, \'" << histo_comms_file
         << "\' using 0:2 axes x1y2 ls 2 t \"% of bytes sent\" with boxes\n";
      fp << "pause -1 \"Press return to continue...\"";

      fp.close();
    }
  }

  if( show_events_histo )
  {
    histo_events_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
    histo_events_file += ".events.dat";

    fp.open( histo_events_file );

    if( !fp.is_open() )
    {
      std::cout << "Error: can't create file " << histo_events_file << std::endl;
      exit( 1 );
    }

    std::cout << "\nGenerating file " << histo_events_file;

    /* Dumping events histo */
    for( auto &counter : events_histo )
    {
      fp << counter.second << "\t";
    }

    fp.close();

    /* Generating .gnuplot file */
    if( !only_dat_file )
    {
      std::string gnuplot_file = new_file_name.substr( 0, new_file_name.find_last_of( '.' ) );
      gnuplot_file += ".events.gnuplot";

      fp.open( gnuplot_file );
      if( !fp.is_open() )
      {
        std::cout << "Error: can't create file " << gnuplot_file << std::endl;
        exit( 1 );
      }

      std::cout << "\nGenerating file " << gnuplot_file;

      auto itEventHisto = events_histo.begin();
      fp << "set title \"Histogram of Events\"\n";
      fp << "set key top right\n";
      fp << "set ylabel \"Num. calls\"\n";
      fp << "set yrange [0:*]\n";
      fp << "set boxwidth 0.9 absolute\n";
      fp << "set style fill  solid 1.00 border -1\n";
      fp << "set style histogram clustered gap 1 title  offset character 0, 0, 0\n";
      fp << "set datafile missing \'-\'\n";
      fp << "set noxtics\n";
      fp << "set style data histograms\n";
      fp << "plot \'" << histo_events_file << "\' using 1 t \"" << itEventHisto->first << "\"";

      for( int i = 1; i < events_histo.size(); ++i )
      {
        ++itEventHisto;
        fp << ", \'\' using " << i + 1 << " t \"" << itEventHisto->first << "\"";
      }

      fp << "\npause -1 \"Press return to continue...\"";

      fp.close();
    }
  }
}


/******************************************************************************
******************        prv_atoll_v       ***********************************
******************************************************************************/
constexpr bool prv_atoll_v( std::string::const_iterator &it, const std::string::const_iterator &end )
{
  return true;
}

template< typename T, typename... Targs >
constexpr bool prv_atoll_v( std::string::const_iterator &it, const std::string::const_iterator &end, T &result, Targs &...Fargs )
{
  result       = 0;
  int negative = 1;

  if( it == end )
    return false;

  if( *it == '-' )
  {
    if( std::is_unsigned< T >::value )
      return false;
    negative = -1;
    ++it;
  }

  if( *it >= '0' && *it <= '9' )
  {
    result = ( *it++ - '0' );
    while( *it >= '0' && *it <= '9' )
      result = ( result * 10 ) + ( *it++ - '0' );

    result *= negative;
  }

  if( it == end )
    return sizeof...( Targs ) == 0;

  return prv_atoll_v( ++it, end, Fargs... );
}


int main( int argc, char *argv[] )
{
  int Matches;
  int id, cpu, appl, task, thread, state, task_rcv, i, j, k, end_line;
  unsigned long long time_1, time_2, call_time, type, value, burst_time, size;
  char *word;
  unsigned long num_iters = 0;

  /* Reading of the program arguments */
  read_args( argc, argv );

  /* Open the files.  If NULL is returned there was an error */
  infile.open( argv[ 1 ], std::ios_base::in );
  if( !infile.is_open() )
  {
    printf( "Error Opening Input File %s\n", argv[ 1 ] );
    exit( 1 );
  }

  ini_progress_bar( argv[ 1 ] );

  /* Process header */
  std::string trace_header;
  std::getline( infile, trace_header );
  proces_header( trace_header.data() );

  /* Processing the trace records */
  std::string current_line;
  // while( ( Matches = fscanf( infile, "%d:%d:%d:%d:%d:%lld:", &id, &cpu, &appl, &task, &thread, &time_1 ) ) != EOF )
  while( !infile.eof() )
  {
    std::getline( infile, current_line );

    if( current_line.empty() || current_line[ 0 ] == '\n' || current_line[ 0 ] == '#' )
    { /* Should be a comment */
      continue;
    }

    show_progress_bar();

    auto itLine = current_line.cbegin();
    prv_atoll_v( itLine, current_line.cend(), id, cpu, appl, task, thread, time_1 );

    /* 1: state; 2: event; 3: comm; 4: global comm */
    switch( id )
    {
      case 1:
        prv_atoll_v( itLine, current_line.cend(), time_2, state );

        /* Burst histogram */
        if( show_bursts_histo && state == 1 )
        {
          burst_time = time_2 - time_1;
          bursts_histo.total_run_time += burst_time;

          if( burst_time <= 1000 )
          {
            i = 0;
          }
          else if( burst_time <= 5000 )
          {
            i = 1;
          }
          else if( burst_time <= 10000 )
          {
            i = 2;
          }
          else if( burst_time <= 50000 )
          {
            i = 3;
          }
          else if( burst_time <= 100000 )
          {
            i = 4;
          }
          else if( burst_time <= 500000 )
          {
            i = 5;
          }
          else if( burst_time <= 1000000 )
          {
            i = 6;
          }
          else if( burst_time <= 5000000 )
          {
            i = 7;
          }
          else if( burst_time <= 10000000 )
          {
            i = 8;
          }
          else if( burst_time <= 50000000 )
          {
            i = 9;
          }
          else if( burst_time <= 100000000 )
          {
            i = 10;
          }
          else if( burst_time <= 500000000 )
          {
            i = 11;
          }
          else if( burst_time <= 1000000000 )
          {
            i = 12;
          }
          else if( burst_time <= 5000000000 )
          {
            i = 13;
          }
          else if( burst_time <= 10000000000 )
          {
            i = 14;
          }
          else
          {
            i = 15;
          }

          bursts_histo.burst_class[ i ] += burst_time;
          ++bursts_histo.n_burst_class[ i ];
        }

        /* If not allowed thread, next event */
        if( rank_threads && ( task < rank_min || task > rank_max ) )
        {
          break;
        }

        /* If we don't have the thread registered yet */
        id = register_thread( appl - 1, task - 1, thread - 1 );

        threads[ id ].total_time += time_2 - time_1;

        if( cpu > 0 )
        {
          threads[ id ].running_time += time_2 - time_1;
        }

        /* If we don't have to compute stats, next event */
        if( cpu == 0 )
        {
          break;
        }

        if( !show_thread_resources )
        {
          break;
        }

        break;

      case 2:
        /* If we don't have to show calls */
        if( !show_thread_calls && !show_events_histo )
          break;

        /* If not allowed thread, next event */
        if( rank_threads && ( task < rank_min || task > rank_max ) )
          break;

        /* If we don't have the thread registered yet */
        id = register_thread( appl - 1, task - 1, thread - 1 );

        while( prv_atoll_v( itLine, current_line.cend(), type, value ) )
        {
          if( show_events_histo && allowed_type( type ) )
          {
            auto itHistotype = events_histo.find( type );
            if( value > 0 && itHistotype != events_histo.end() )
            {
              ++itHistotype->second;
            }

            if( itHistotype == events_histo.end() )
            {
              events_histo[ type ] = 1;
            }
          }

          if( show_thread_calls )
          {
            if( allowed_type( type ) )
            {
              if( !calls_exclusive_time )
                update_call_stats( id, type, value, time_1 );
              else
                update_call_stats_exclusive( id, type, value, time_1 );
            }
          }
        }

        break;

      case 3:
        long long int dummyPhySendTime, dummyLogRecvTime, dummyPhyRecvTime;
        int dummyRecvCPU, dummyRecvAppl, dummyRecvThread, dummyTag;
        prv_atoll_v( itLine,
                     current_line.cend(),
                     dummyPhySendTime,
                     dummyRecvCPU,
                     dummyRecvAppl,
                     task_rcv,
                     dummyRecvThread,
                     dummyLogRecvTime,
                     dummyPhyRecvTime,
                     size,
                     dummyTag );

        if( show_comms_histo )
        {
          comms_histo.total_bytes_send += size;

          if( size <= 10 )
            i = 0;
          else if( size <= 100 )
            i = 1;
          else if( size <= 1024 )
            i = 2;
          else if( size <= 10240 )
            i = 3;
          else if( size <= 102400 )
            i = 4;
          else if( size <= 1048576 )
            i = 5;
          else if( size <= 10485760 )
            i = 6;
          else
            i = 7;

          comms_histo.comms_class[ i ] += size;

          ++comms_histo.n_comms_class[ i ];
        }

        /* If we don't have to show calls */
        if( !show_comms )
          break;

        /* If not allowed thread, next event */
        if( rank_threads && ( task < rank_min || task > rank_max ) )
          break;

        /* If we don't have the thread registered yet */
        id = register_thread( appl - 1, task - 1, thread - 1 );

        inc_comm_counter( id, task_rcv, size );
        break;

      case 4:
        break;

      default:
        break;
    }
  }

  end_progress_bar();

  if( show_thread_calls )
  {
    std::cout << "\nGenerating call statistic in log " << logfile;
    write_thread_call_stats();
  }

  if( show_bursts_histo || show_comms_histo || show_events_histo )
    write_histos();

  std::cout << "\n\n";

  /* Close the files */
  infile.close();
}
