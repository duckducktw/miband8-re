import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.mem.*;

public class RefsIntoRange2 extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        long lo = Long.decode(a[0]), hi = Long.decode(a[1]);
        ReferenceManager rm = currentProgram.getReferenceManager();
        ReferenceIterator it = rm.getReferenceIterator(currentProgram.getMinAddress());
        int c = 0, total = 0;
        Memory mem = currentProgram.getMemory();
        while (it.hasNext()) {
            Reference r = it.next();
            total++;
            if (r.getReferenceType().isFlow()) continue;
            Address to = r.getToAddress();
            if (to.getOffset() >= lo && to.getOffset() < hi) {
                Address from = r.getFromAddress();
                Function f = currentProgram.getFunctionManager().getFunctionContaining(from);
                String str = "";
                try { byte[] buf = new byte[30]; int n = mem.getBytes(to, buf, 0, 30); str = new String(buf, 0, n, "UTF-8").replace("\0", "|"); } catch (Exception e) {}
                println("REFIN " + from + " -> " + to + " type=" + r.getReferenceType() + " fn=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()) + " str=" + str);
                c++;
            }
        }
        println("non-flow refs into range: " + c + " of total " + total);
    }
}
