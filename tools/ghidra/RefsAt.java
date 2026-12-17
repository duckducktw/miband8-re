import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.util.*;

public class RefsAt extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        for (String s : a) {
            Address t = toAddr(Long.decode(s));
            println("== " + t);
            ReferenceIterator it = currentProgram.getReferenceManager().getReferencesTo(t);
            int c=0;
            while (it.hasNext()) {
                Reference r = it.next();
                Address from = r.getFromAddress();
                Function f = currentProgram.getFunctionManager().getFunctionContaining(from);
                println("  <- " + from + " type=" + r.getReferenceType() + " fn=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
                c++;
            }
            println("  refsTo=" + c);
        }
    }
}
