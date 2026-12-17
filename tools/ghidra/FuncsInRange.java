import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import java.util.*;

public class FuncsInRange extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        long lo = Long.decode(a[0]), hi = Long.decode(a[1]);
        FunctionManager fm = currentProgram.getFunctionManager();
        for (Function f : fm.getFunctions(toAddr(lo), true)) {
            if (f.getEntryPoint().getOffset() >= hi) break;
            println(String.format("%08x size=%d name=%s", f.getEntryPoint().getOffset(), f.getBody().getNumAddresses(), f.getName()));
        }
    }
}
