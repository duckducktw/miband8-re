import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.util.*;

public class RefsTo extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        for (String sarg : a) {
            long v = Long.decode(sarg);
            Address t = toAddr(v);
            println("REFS to " + t);
            Iterator<Reference> it = currentProgram.getReferenceManager().getReferencesTo(t);
            int c = 0;
            while (it.hasNext()) {
                Reference r = it.next();
                Address from = r.getFromAddress();
                Function f = currentProgram.getFunctionManager().getFunctionContaining(from);
                println("  <- " + from + " type=" + r.getReferenceType() + " fn=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
                c++;
            }
            println("  count=" + c);
        }
    }
}
