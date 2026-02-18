# Grapes

Desktop audio + mic mixer tool for pulseaudio.  
made for apps that supports screen sharing but has no audio support yet.  

## How it works

Grapes creates two sinks:

- **Grapes-Monitor**, apps are redirected here and played back to the default output.  
- **Grapes-Mix**, combines monitor audio + selected mic into a single source.  

Excluded apps are left on the default output sink.  

## How to run

```sh
pip install -r requirements.txt
python grapes.py
```

Then, in the app you're using, set the mic input to **Grapes-Mix**.  

You can edit `grapes.json` to exclude any apps from being redirected.