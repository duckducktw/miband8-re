import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.mem.*;
import java.util.*;

public class ApiXrefs2 extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        long lo = Long.decode(a.length > 0 ? a[0] : "0x3bd600");
        long hi = Long.decode(a.length > 1 ? a[1] : "0x3bd950");
        Memory mem = currentProgram.getMemory();
        List<Address> strs = new ArrayList<>();
        Address p = toAddr(lo);
        while (p.getOffset() < hi) {
            byte b = mem.getByte(p);
            if (b >= 32 && b < 127) {
                strs.add(p);
                while (p.getOffset() < hi && mem.getByte(p) >= 32 && mem.getByte(p) < 127) p = p.add(1);
            }
            p = p.add(1);
        }
        println("strings found: " + strs.size());
        ReferenceManager rm = currentProgram.getReferenceManager();
        int total = 0;
        for (Address s : strs) {
            Iterator<Reference> it = rm.getReferencesTo(s);
            String str = "";
            try { byte[] buf = new byte[40]; int n = mem.getBytes(s, buf, 0, 40); str = new String(buf, 0, n, "UTF-8").replace("\0", "|"); } catch (Exception e) {}
            while (it.hasNext()) {
                Reference r = it.next();
                Address from = r.getFromAddress();
                Function f = currentProgram.getFunctionManager().getFunctionContaining(from);
                println("REF " + s + " (" + str + ") <- " + from + " type=" + r.getReferenceType() + " fn=" + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
                total++;
            }
        }
        println("total refs: " + total);
    }
}
