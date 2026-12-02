import gui.settings as settings

from .Event import Event


class TTLEvent(Event):

    def __init__(self, time, duration, device, state):
        """Turns a TTL device on or off"""
        Event.__init__(self, time=time, duration=duration, device=device)
        self.priority = 30
        self.state = state
        assert device.mode == "output", "TTL can only be either input or output, not both"

    def clone(self):
        return type(self)(time=self.time, duration=self.duration, device=self.device, state=self.state)

    def generatePrepareCode(self):
        return None

    def generateRunCode(self):
        return f"""
        self.{self.device.name}.{"on" if self.state else "off"}()"""


class TTLTriggerEvent(Event):

    MIN_REACTION_TIME = 1e-5
    # Initial scheduling margin, validated on our loopback setup.
    CLOSE_SCHEDULING_MARGIN = 2e-4

    def __init__(self, time, duration, device):
        """Waits for a TTL trigger"""
        Event.__init__(self, time=time, duration=duration, device=device)
        assert device.mode == "input", "TTL can only be either input or output, not both"

        self.durationVariableName = self.device.generateVariableName("trigger_duration")
        self.tEndVariableName = self.device.generateVariableName("tEnd")
        self.tEdgeVariableName = self.device.generateVariableName("tEdge")
        self.tCloseVariableName = self.device.generateVariableName("tClose")
        self.closeMarginVariableName = self.device.generateVariableName("close_margin")

    def clone(self):
        return type(self)(
            time=self.time,
            duration=self.duration,
            device=self.device,
        )

    
    def generatePrepareCode(self):
        if self.duration <= self.MIN_REACTION_TIME:
            raise ValueError(
                "Trigger wait duration must exceed "
                "the minimum reaction time."
            )

        return f"""
        self.{self.durationVariableName} = self.core.seconds_to_mu(
            {self.duration} - {self.MIN_REACTION_TIME}
        )
        self.{self.closeMarginVariableName} = self.core.seconds_to_mu(
            {self.CLOSE_SCHEDULING_MARGIN}
        )"""


    def generateRunCode(self):
        runCode = f"""
        {self.tEndVariableName} = now_mu() + self.{self.durationVariableName}
        self.{self.device.name}._set_sensitivity(1)
        {self.tEdgeVariableName} = self.{self.device.name}.timestamp_mu({self.tEndVariableName})
        {self.tCloseVariableName} = self.core.get_rtio_counter_mu() + self.{self.closeMarginVariableName}
        if {self.tCloseVariableName} < now_mu() + self.{self.closeMarginVariableName}:
            {self.tCloseVariableName} = now_mu() + self.{self.closeMarginVariableName}
        at_mu({self.tCloseVariableName})
        self.{self.device.name}._set_sensitivity(0)"""

        if not settings.getRelativeTimestampsEnabled():
            runCode += f"""
        start_mu += ({self.tCloseVariableName} - {self.tEndVariableName})"""

        return runCode


    def getTimeCursorShift(self):
        return self.duration - TTLTriggerEvent.MIN_REACTION_TIME
