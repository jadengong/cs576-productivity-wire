"""Print commands for a demo; never changes the operating-system workspace."""
import argparse
import asyncio
import json

from websockets.asyncio.client import connect


async def main(url, mode):
    async with connect(url) as socket:
        print(f"Mock host connected to {url}", flush=True)
        async for message in socket:
            command = json.loads(message)
            print(json.dumps(command, indent=2), flush=True)
            if mode != "none":
                acknowledgement = {"event_id": command["event_id"], "status": mode}
                await socket.send(json.dumps(acknowledgement))
                print(f"Simulated acknowledgement: {mode}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/ws/hosts/host-01")
    parser.add_argument("--ack", choices=("completed", "failed", "none"), default="none")
    args = parser.parse_args()
    asyncio.run(main(args.url, args.ack))
