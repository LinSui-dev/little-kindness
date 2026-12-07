"""Forward an encrypted tunnel stream through an existing local HTTP proxy.

Only binds loopback. It does not terminate TLS, alter certificates, or inspect traffic.
Used for the SSH fallback because OpenSSH does not use HTTPS_PROXY on its own.
"""
import argparse
import asyncio
import ipaddress
from urllib.parse import urlsplit


async def run(args):
    proxy = urlsplit(args.proxy)
    if proxy.scheme != 'http' or proxy.username or proxy.password or not proxy.hostname:
        raise SystemExit('Use an existing unauthenticated local HTTP proxy URL.')
    if proxy.hostname != 'localhost' and not ipaddress.ip_address(proxy.hostname).is_loopback:
        raise SystemExit('Only an existing loopback proxy is supported.')

    async def connected(reader, writer):
        upstream = None
        tasks = []
        try:
            remote, upstream = await asyncio.wait_for(asyncio.open_connection(proxy.hostname, proxy.port or 80), timeout=10)
            target = args.target
            upstream.write(f'CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n'.encode('ascii'))
            await upstream.drain()
            headers = await asyncio.wait_for(remote.readuntil(b'\r\n\r\n'), timeout=15)
            if len(headers) > 16384 or headers.split(b'\r\n', 1)[0].split()[1] != b'200':
                raise ConnectionError('Local proxy refused the CONNECT request')

            async def copy(source, destination):
                while chunk := await source.read(65536):
                    destination.write(chunk)
                    await destination.drain()

            tasks = [asyncio.create_task(copy(reader, upstream)), asyncio.create_task(copy(remote, writer))]
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (OSError, asyncio.TimeoutError, ConnectionError, IndexError, asyncio.IncompleteReadError) as exc:
            print(f'Edge relay connection ended: {type(exc).__name__}', flush=True)
        finally:
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            for stream in (upstream, writer):
                if stream is not None:
                    stream.close()
                    try:
                        await stream.wait_closed()
                    except OSError:
                        pass

    server = await asyncio.start_server(connected, '127.0.0.1', args.port)
    print(f'Encrypted tunnel relay listening on 127.0.0.1:{args.port}', flush=True)
    async with server:
        await server.serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--proxy', required=True)
    parser.add_argument('--port', type=int, default=17844)
    parser.add_argument('--target', choices=['region1.v2.argotunnel.com:7844', 'localhost.run:22'], default='region1.v2.argotunnel.com:7844')
    asyncio.run(run(parser.parse_args()))
