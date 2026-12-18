
from .Event import Event


class AD9912Event(Event):
    """Generate single-tone frequency/phase,
    attenuation and RF switch events."""

    def __init__(
        self, time, duration, device,
        switch, freq, phase, attenuation
    ):
        super().__init__(
            time=time,
            duration=duration,
            device=device
        )

        self.switch = switch
        self.freq = freq
        self.phase = phase
        self.attenuation = attenuation

        if (freq is None) != (phase is None):
            raise ValueError(
                f"{device.name}: frequency and phase "
                "must be set together"
            )

        self.variableNameFreq = None
        self.variableNamePhase = None

        if freq is not None:
            self.variableNameFreq = (
                device.generateVariableName("freq")
            )
            self.variableNamePhase = (
                device.generateVariableName("phase")
            )

            device.needInit()
            device.cpld.needInit()

        if attenuation is not None:
            device.cpld.needGetAtt()

    def clone(self):
        return type(self)(
            time=self.time,
            duration=self.duration,
            device=self.device,
            switch=self.switch,
            freq=self.freq,
            phase=self.phase,
            attenuation=self.attenuation,
        )

    def generatePrepareCode(self):
        if self.freq is None:
            return ""

        # Preserve the 48-bit frequency tuning word.
        # Phase 1.0 is equivalent to 0.0.
        return f"""
        self.{self.variableNameFreq} = self.{self.device.name}.frequency_to_ftw({self.freq!r})
        self.{self.variableNamePhase} = self.{self.device.name}.turns_to_pow({self.phase % 1.0!r})"""

    def generateRunCode(self):
        code = ""
        name = self.device.name

        if self.switch is False:
            code += f"""
        self.{name}.sw.off()"""

        if self.attenuation is not None:
            code += f"""
        self.{name}.set_att({self.attenuation!r}*dB)"""

        if self.freq is not None:
            code += f"""
        self.{name}.set_mu(self.{self.variableNameFreq}, pow_=self.{self.variableNamePhase})"""

        if self.switch is True:
            code += f"""
        self.{name}.sw.on()"""

        return code
