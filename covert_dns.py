
from datetime import datetime, timedelta
import dns.message
import dns.query
import dns.rdatatype
import time
import argparse
import sys

#transmit a bit once per this many seconds
sleep_seconds = 1.5

# roll back around to the front of the ring every 25 hrs.
# rfc2308 suggests no more that 1 day ttl for negative caching.
tx_ring_size = int(60 * 60 * 25 / sleep_seconds)

#
# Helper methods
#
def sleep_until(target_time):
    now = datetime.now()
    if target_time > now:
        remaining_seconds = (target_time - now).total_seconds()
        time.sleep(remaining_seconds)
    else:
        # print("Warning: Target time is in the past. No sleep performed.")
        # print("difference: ", (target_time - now).total_seconds())
        pass

def ascii_to_bitstream(string):
    bitstream = ""
    for char in string:
        bits = bin(ord(char))[2:]
        bits = "0" * (8 - len(bits)) + bits
        bitstream += bits
    return bitstream

def bitstream_to_ascii(bitstream):
    ascii_string = ""
    for i in range(0, len(bitstream), 8):
        byte = bitstream[i:i+8]
        ascii_string += chr(int(byte, 2))
    return ascii_string


#
# Actual covert channel stuff
#

def transmit_dns_requests(server, hostname, count=25, timeout=.3):
    total = 0
    total_time = 0
    times = []
    for i in range(count):
        t = time.time()
        
        #more accurate timing information would probably make this more channel more reliable
        # (not being in python would help...)
        query = dns.message.make_query(hostname, dns.rdatatype.CNAME)
        try:
            response = dns.query.udp(query, server, timeout=timeout)
        except dns.exception.Timeout:
            # print("timeout!")
            continue
        total += len(response.answer)
        delta = time.time() - t
        total_time += delta
        times.append(delta)

    return sum(times) / len(times)

def transmit_bitstream(server, hostname, bitstream):
    bitstream = ascii_to_bitstream(bitstream)
    print("going to transmit:", bitstream)

    target_time = datetime.now()
    i = 0
    for bit in bitstream:
        
        print(bit, end="")
        sys.stdout.flush()
        
        #if we're going to transmit a 0, query even number.
        #for a 1, query odd. receiver will be able to tell which.
        if bit == "0":
            txhostname = hex(i)[2:] + "." + hostname
            
        else:
            txhostname = hex(i + 1)[2:] + "." + hostname
        i = (i + 2) % tx_ring_size
        
        # send 50 requests to ensure message gets cached for a reasonable number of machines
        transmit_dns_requests(server, txhostname, count=50)
        
        #and wait to sync
        target_time += timedelta(seconds=sleep_seconds)
        sleep_until(target_time)
        
def recv_bitstream(server, hostname):
    i = 0
    target_time = datetime.now()
    last_8_deltas = []
    last_8_times = []
    bitstream = ""
    while True:
        
        current_hostname0 = hex(i)[2:] + "." + hostname
        current_hostname1 = hex(i+1)[2:] + "." + hostname
        i = (i + 2) % tx_ring_size
        
        #query both options a few times and record the avg response time
        time0 = transmit_dns_requests(server, current_hostname0, count=25)
        time1 = transmit_dns_requests(server, current_hostname1, count=25)
        
        # the one faster to respond has been querried more recently, and so represents the tx'd bit.
        if time0 < time1:
            bit = "0"
        else:
            bit = "1"
        bitstream += bit
        
        print(bit, end="")
        sys.stdout.flush()
        
        
        # check if we've seen relatively little difference between the two queries for some time
        # if that's the case, we're probably not getting any real data anymore.
        last_8_times.append(time0 + time1)
        last_8_deltas.append(abs(time0 - time1))
        if len(last_8_deltas) > 8:
            last_8_deltas.pop(0)
            last_8_times.pop(0)
        

        if len(last_8_deltas) == 8 and sum(last_8_deltas) / sum(last_8_times) < 0.03:
            print()
            print("bitstream likely ended")
            break
        
        # wait to sync
        target_time += timedelta(seconds=sleep_seconds)
        sleep_until(target_time)
    
    #pad to multiple of 8 bytes and interpret as ascii
    bitstream = bitstream + "0" * ((8 - len(bitstream) % 8) % 8)
    ascii_string = bitstream_to_ascii(bitstream)
    print("interpreted as:\n", ascii_string)
    

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("hostname", help="The hostname to base transmissions off of")
    parser.add_argument("--tx", help="Transmit this string (or recv if not specified)")
    parser.add_argument("--server", default="8.8.8.8", help="The DNS server to query (default: google (8.8.8.8))")
    
    args = parser.parse_args()

    bitstream = args.tx
    if bitstream is not None:
        transmit_bitstream(args.server, args.hostname, bitstream)
    else:
        recv_bitstream(args.server, args.hostname)
        

if __name__ == "__main__":
    main()
