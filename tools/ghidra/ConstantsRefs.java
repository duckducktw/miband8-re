import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.mem.*;
import java.util.*;

public class ConstantsRefs extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        Memory mem = currentProgram.getMemory();
        ReferenceManager rm = currentProgram.getReferenceManager();
        for (String s : a) {
            long v = Long.decode(s);
            byte[] pat = new byte[]{(byte)(v & 0xff), (byte)((v>>8)&0xff), (byte)((v>>16)&0xff), (byte)((v>>24)&0xff)};
            println("=== constant " + s);
            Address cur = currentProgram.getMinAddress();
            int hits = 0;
            while (cur != null) {
                Address found = mem.findBytes(cur, pat, null, true, monitor);
                if (found == null) break;
                hits++;
                Iterator<Reference> it = rm.getReferencesTo(found);
                boolean any = false;
                while (it.hasNext()) {
                    Reference r = it.next();
                    Address from = r.getFromAddress();
                    Function f = currentProgram.getFunctionManager().getFunctionContaining(from);
                    println("  literal@" + found + " <- " + from + " type=" + r.getReferenceType() + " fn=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
                    any = true;
                }
                if (!any) println("  literal@" + found + " (no refs)");
                cur = found.add(1);
                if (hits > 60) { println("  ... too many"); break; }
            }
        }
    }
}
