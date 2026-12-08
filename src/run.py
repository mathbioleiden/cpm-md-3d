import subprocess
import time
import socket
import sys
from pathlib import Path
from .parameter_file import load_file, copy_parfile
import click

def wait_for_server(host, port, timeout=30):
    """Wait until a server is available on a given host and port.

    Args:
        host (str): The hostname or IP address.
        port (int): The port number.
        timeout (int): Maximum number of seconds to wait.

    Returns:
        bool: True if the server is available, False if timed out.
    """
    start_time = time.time()
    while True:
        try:
            with socket.create_connection((host, port), timeout=2):
                print(f"Server on {host}:{port} is ready!")
                return True
        except (ConnectionRefusedError, socket.timeout):
            if time.time() - start_time > timeout:
                print(f"Timeout reached: Server on {host}:{port} did not start within {timeout} seconds.")
                return False
            time.sleep(0.5)  # Wait a short period before retrying


def find_free_port():
    with socket.socket() as s:
        s.bind(("", 0))  # Bind to a free port provided by the host.
        return s.getsockname()[1]

#turn main into a click command so that it can be called from the command line with a parameter file argument
@click.command()
@click.argument("parfile")

def main(parfile):
    """
    Starts the ECM and CPM servers using the provided parameter file. The ECM server is started first, and the script waits until it is ready before starting the CPM server. Both servers' outputs are logged to files in the specified output folder.
    """
    output_folder = load_file(parfile).input_output.output_folder
    Path(output_folder).mkdir(exist_ok=True)
    copy_parfile(output_folder, parfile)

    # Find a free port for the ECM server to bind to
    port = find_free_port()
    ecm_code_output = open(f"{output_folder}/ecm.txt", "w")

    # Start the ECM server as a subprocess
    ecm_code = subprocess.Popen(
        [
            (Path(__file__).resolve().parent / "../.venv/bin/python3").__str__(),
            (Path(__file__).resolve().parent / "python_server.py").__str__(),
            str(port),
            parfile,
        ],
        stdout=ecm_code_output,
        stderr=ecm_code_output,
    )
    print("Start ecm!")
    # Wait until the ECM server has bound its port instead of a fixed 5 s sleep
    # (imports can take much longer on slow/network file systems, e.g. ALICE).
    # Checked by trying to bind the port ourselves, NOT by connecting: the ECM
    # server accepts only one connection, so a test connection would steal it.

    # Wait for the ECM server to bind its port
    start = time.time()
    while True:
        if ecm_code.poll() is not None:
            print(f"ECM server exited early (code {ecm_code.returncode}); see {output_folder}/ecm.txt")
            sys.exit(1)
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                break  # port taken -> ECM server is bound
        if time.time() - start > 1800:
            print("ECM server did not open its port within 30 min. Exiting.")
            ecm_code.kill()
            sys.exit(1)
        time.sleep(1)
    time.sleep(1)  # let it reach listen() right after bind()
    print(f"ECM server ready after {time.time() - start:.0f} s")

#    if not wait_for_server("127.0.0.1", port, timeout=30):
#        print("Python server did not start in time. Exiting.")
#        sys.exit(1)


    connection_adress = f"127.0.0.1:{port}"
    print(port, connection_adress)
    cpm_code_output = open(f"{output_folder}/cpm.txt", "w")
    cpm_code = subprocess.Popen(
        [
            ## "../venv/bin/python3",
            (Path(__file__).resolve().parent / "../.venv/bin/python3").__str__(),
            (Path(__file__).resolve().parent / "rust_server.py").__str__(),
            parfile,
        ],
        env=dict(
            CONNADRESS=connection_adress,
            RUST_BACKTRACE="1",
        ),
        stdout=cpm_code_output,
        stderr=cpm_code_output,
    )

    cpm_code.wait()
    cpm_code_output.flush()
    ecm_code_output.flush()
    cpm_code_output.close()
    ecm_code_output.close()
    print("Simulation complete!")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        parfile = Path(sys.argv[1])
        if not parfile:
            raise FileNotFoundError(f"Parameterfile {sys.argv[1]} not found.")
    else:
        raise RuntimeError(
            'No parameterfile supplied. Please run as "python run.py NAMEOFPARFILE"'
        )

    main(sys.argv[1])
