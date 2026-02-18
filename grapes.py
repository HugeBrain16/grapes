import os
import sys
import json
import asyncio
import pulsectl_asyncio as pulsectl

def can_color():
    term = os.environ.get("TERM", "")
    if term == "" or term == "dumb":
        return False

    if sys.stdout.isatty():
        return False

    return True

TEXT_BOLD = "\033[1m" if not can_color() else ""
TEXT_CLEAR = "\033[0m" if not can_color() else ""
TEXT_RED = "\033[31m" if not can_color() else ""
TEXT_DIM = "\033[90m" if not can_color() else ""

def is_hardware_sink(sink):
    bus = sink.proplist.get("device.bus", "")
    driver = sink.proplist.get("alsa.driver_name", "")

    if bus in ("pci", "usb") and driver:
        return True

    return False


class Session:
    def __init__(self):
        self.pulse = None
        self.loop = None

        self.monitor = None
        self.monitor_module = None

        self.mix = None
        self.mix_module = None

        self.monitor_loopback = None
        self.mix_mic_loopback = None
        self.mix_aud_loopback = None

        self.cfg = {"exception": []}

        self.is_running = False
        self.task_listen = None

    def config(self, file):
        if not os.path.isfile(file):
            with open(file, "w") as cfg:
                cfg.write(json.dumps(self.cfg, indent=4))

        with open(file, "r") as cfg:
            self.cfg = json.load(cfg)

    async def get_sink_from_module(self, module_id):
        for sink in await self.pulse.sink_list():
            if sink.owner_module == module_id:
                return sink

    async def listen(self):
        try:
            while self.is_running:
                apps = await self.pulse.sink_input_list()

                for app in apps:
                    if app.sink == self.mix.index:
                        continue

                    name = app.proplist.get("application.name")
                    if not name:
                        continue

                    if name not in self.cfg["exception"]:
                        if app.sink != self.monitor.index:
                            print(f"Redirecting {name}[{app.index}]...")
                            await self.pulse.sink_input_move(
                                app.index, self.monitor.index
                            )

                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            pass

    async def start(self):
        self.loop = asyncio.get_event_loop()

        async with pulsectl.PulseAsync("grapes") as pulse:
            self.pulse = pulse

            idx = 0
            mic = None
            mic_list = []
            for source in await pulse.source_list():
                if not source.name.startswith("grapes") and not source.name.endswith(".monitor"):
                    idx = idx + 1
                    mic_list.append(source)
                    print(f"{idx}). {source.description} {TEXT_DIM}({source.name}){TEXT_CLEAR}")

            try:
                mic_select = input("Select microphone input: ")
                mic_select = int(mic_select)
                mic = mic_list[mic_select - 1]
            except KeyboardInterrupt:
                self.is_running = False
                return await self.cleanup()
            except (ValueError, IndexError):
                print(f"{TEXT_RED}Invalid selection!{TEXT_CLEAR}")
                return await self.cleanup()

            mic_source = mic.name
            if not is_hardware_sink(mic):
                mic_source += ".monitor"

            self.monitor_module = await pulse.module_load(
                "module-null-sink",
                "sink_name=grapes_monitor "
                "sink_properties=device.description=Grapes-Monitor",
            )
            self.monitor = await self.get_sink_from_module(self.monitor_module)
            self.mix_module = await pulse.module_load(
                "module-null-sink",
                "sink_name=grapes_mix "
                "sink_properties=device.description=Grapes-Mix",
            )
            self.mix = await self.get_sink_from_module(self.mix_module)

            self.monitor_loopback = await pulse.module_load(
                "module-loopback",
                "source=grapes_monitor.monitor "
                "sink_input_properties='media.name=\"Grapes (Monitor)\"'"
            )

            self.mix_mic_loopback = await pulse.module_load(
                "module-loopback",
                f"source={mic_source} "
                "sink=grapes_mix "
                "sink_input_properties='media.name=\"Grapes (Microphone)\"'"
            )
            self.mix_aud_loopback = await pulse.module_load(
                "module-loopback",
                "source=grapes_monitor.monitor "
                "sink=grapes_mix "
                "sink_input_properties='media.name=\"Grapes (Applications)\"'"
            )
            print(
                f"Running... {TEXT_BOLD}Ctrl+C{TEXT_CLEAR} to quit.\n"
                f"Set your microphone input to {TEXT_BOLD}Grapes-Mix{TEXT_CLEAR} on apps.\n"
            )

            self.is_running = True
            self.task_listen = self.loop.create_task(self.listen())

            try:
                while self.is_running:
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                self.is_running = False
                await self.cleanup()

    async def cleanup(self):
        if self.task_listen:
            self.task_listen.cancel()
            await self.task_listen

        if self.monitor_loopback:
            await self.pulse.module_unload(self.monitor_loopback)
        if self.mix_mic_loopback:
            await self.pulse.module_unload(self.mix_mic_loopback)
        if self.mix_aud_loopback:
            await self.pulse.module_unload(self.mix_aud_loopback)

        for sink in await self.pulse.sink_list():
            if sink.name in ("grapes_monitor", "grapes_mix"):
                await self.pulse.module_unload(sink.owner_module)

        for module in await self.pulse.module_list():
            if not module.argument:
                continue

            if "Grapes (Monitor)" in module.argument:
                await self.pulse.module_unload(module.index)
            elif "Grapes (Microphone)" in module.argument:
                await self.pulse.module_unload(module.index)
            elif "Grapes (Applications)" in module.argument:
                await self.pulse.module_unload(module.index)


if __name__ == "__main__":
    session = Session()
    session.config("grapes.json")

    try:
        asyncio.run(session.start())
    except KeyboardInterrupt:
        pass
