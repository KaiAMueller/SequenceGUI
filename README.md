
# SequenceGUI
The SequenceGUI is a laboratory software that manages and controls an ARTIQ/Sinara system. The interface lets the user assemble a sequence for a quantum experiment using very few clicks and an intuitive drag & drop system.

Based on the ARTIQ architecture provided by M-Labs (https://github.com/m-labs/artiq) and the Sinara open-source hardware.


## Installation

Installing required packages (Python = 3.10):

### SequenceGUI install:


pip install numpy scipy PySide6 qasync pyqtgraph gitpython pyqtdarktheme-fork watchdog playsound==1.2.2 git+https://github.com/m-labs/sipyco

Starting SequenceGUI:

    python main.py

The launcher will ask you for your conda directory to start the artiq_master. For that follow corresponding installation instructions (https://m-labs.hk/artiq/manual/installing.html#installing-via-conda-deprecated).
Or manually start the artiq_master with `artiq_master` in the terminal in the appropriate conda environment and directory containing the device_db.py of your setup. You can also use msys or nix (with wsl on windows) to manually run the artiq_master. However, the launcher can currently only start it automatically via conda.

After creating a project, the program will attempt to update your device_db.py to add a new entry for running RPCs. It may ask you to restart the artiq_master if it was started manually.

## How to Use
![gui_example.png](./resources/images/gui_example.png)

### Sequence Editor
Click here ❶ on the plus sign to create a new sequence.

At ❷ you can select sequences, with a right click you can rename or delete them.

The green play button at ❸ runs the currently selected sequence.

The button at ❹ shows the compiled ARTIQ code without running it.

### Playlist
Shows a list of all running and queued sequences. With a right click you can stop a specific sequence.

### Log
Shows a log of the program, different colors correspond to different levels of severity. The broom icon clears the log.

### Lab Setup
With a click on the plus-symbol at the bottom you can select an entry from the device_db, which you want to control in a sequence. Afterwards, you can give it a name with which you want to reference it, e.g. "Camera trigger".

### RPC
Create Python scripts that can be selected and run as RPC inside the sequence.

### Variables
Create a variable in **Variables** and choose **Numeric** or **Boolean**. A new variable starts at 0. Changing it to Boolean gives it an OFF default. Click the default to toggle it.

Right-click an ON/OFF button in the sequence and select a Boolean variable. A bound control shows a name such as `$Gate`. Hover over a variable in the sequence to see its full name. Boolean buttons also show the default state. Numeric aliases show the corresponding variable path. To remove the binding, click the bound control and choose **Fixed ON** or **Fixed OFF**. A single variable can control several buttons.

- For TTL outputs, right-click the state directly. The Lab Setup inversion setting still applies.
- For Urukul AD9910, Urukul AD9912 and Mirny, open the port configuration and enable **Set Switch**. Right-click the ON/OFF button beside it. With **Set Switch** disabled the sequence leaves the switch unchanged.
- For whole segments, right-click the ON/OFF button at the top. An OFF segment skips its actions and duration. To switch an output off explicitly, keep the segment enabled and set the output to OFF.

Existing fixed settings and text variables remain valid. Save a backup before using bindings in an existing crate. Older GUI versions cannot interpret the new variable references.

### Multi Run
Choose **scan** mode and add at least one variable to each dimension. All variables in the same dimension step together. Separate dimensions produce every combination, with the last dimension changing fastest. Each variable can appear once per scan.

For example, enter `Freq` in a frequency field set to MHz and `Phase` in the phase field. Bind the channel switch to a Boolean variable called `Gate`. Then configure the following scan.

| Dimension | Steps | Variable | Mode | Values |
| --- | ---: | --- | --- | --- |
| dim0 | 3 | Freq | linear | 4 to 6 |
| dim0 | 3 | Phase | data list | 0, 0.25, 0.5 |
| dim1 | 2 | Gate | OFF / ON | OFF, ON |

This gives six points. Each frequency and phase pair runs once with the switch OFF and once with it ON. To alternate states along a single dimension, put `Gate` in that dimension and use **OFF / ON** or **ON / OFF**. For a custom pattern, choose **data list** and enter one value per step, such as `OFF, ON, ON`. Boolean lists also accept `0` and `1` or `false` and `true`.

- **Preview** lists each point and its duration in execution order. The code button displays the generated experiment. Both work offline.
- **Core** submits one experiment for up to 100 points across all dimensions. Each point needs a positive duration. The generated `sequenceJson` records each point's parameters. Sequence RPCs receive that point's variables in `runVariables`.
- **Queue** submits one experiment per point. Use it for longer scans or sequences with a pre-compilation RPC.

Core Scan points run consecutively. Outputs keep their last state between points unless a segment changes them. Include explicit starting and final states where needed.

To run the offline tests in the SequenceGUI Python environment, use `python -m unittest discover -s tests -p "test_*.py"`. They use Qt offscreen and a mock scheduler.

### Table Sequence View
A table view of the sequence for overview.

### Git
The current state of the project is also a git repository to simplify version control and backup of the experiment. Here you can use simple git features like commiting, branching and reversing.

## Sequences
With a right click you can create a new column that represents a time step. You can add the devices you created earlier into this time step and define what kind of properties the device should have. These properties will be set at the beginning of the time step. After the duration of the time step is over, the properties of the next time step will be set. This means that once you set a TTL to 'ON', for example, the port remains in this state until you set it to 'off' in a future time step. One exception is the Sampler module, which only samples during the time step. You must add it to every time step in which you want to record data. The data will be saved together with some other metadata (e.g. the entire sequence) into the result folder.

You can right click to delete time steps or drag and drop to reorganize them. If the enable toggle at the top of a time step is set to 'off', the entire column will be ignored during compilation and execution.

The timing of properties during one time step might not be perfectly accurate (some parameters might get shifted by a few ns), but it is deterministic.


## License
This project is licensed under GPLv3.

Copyright © 2024

German Aerospace Center (DLR), Insitute for Satellite Geodesy and Inertial Sensing, Hannover

![sequence_example.png](./resources/images/dlr.png)

Leibniz University Hannover (LUH), Insitute of Quantum Optics (IQO), Hannover

![sequence_example.png](./resources/images/luh.png) 


## Funding

QVLS-iLabs as part of the initiative
“Clusters4Future” is funded by the
Federal Ministry of Education and Research (BMBF)
(Grant No. 03ZU1209IB).

![sequence_example.png](./resources/images/Clusters4Future_Foederlogo_RGB-ENG.png)

Part of this research was funded by the Federal
Ministry for Economic Affairs and Climate
Action (BMWK) due to an enactment of the German
Bundestag under Grant 50NA2106 (QGyro+).

![sequence_example.png](./resources/images/bmwk.png)

