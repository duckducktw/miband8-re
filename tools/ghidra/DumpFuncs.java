import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.app.decompiler.*;

public class DumpFuncs extends GhidraScript {
    public void run() throws Exception {
        String[] a = getScriptArgs();
        long from = Long.decode(a.length > 0 ? a[0] : "0xeb000");
        long to = Long.decode(a.length > 1 ? a[1] : "0xec500");
        boolean dump = a.length > 2 && a[2].equals("dump");
        FunctionManager fm = currentProgram.getFunctionManager();
        FunctionIterator it = fm.getFunctions(toAddr(from), true);
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        while (it.hasNext()) {
            Function f = it.next();
            if (f.getEntryPoint().getOffset() > to) break;
            println("FUNC " + f.getName() + " @ " + f.getEntryPoint() + " size=" + f.getBody().getNumAddresses());
            if (dump) {
                DecompileResults res = di.decompileFunction(f, 30, monitor);
                if (res != null && res.decompileCompleted()) {
                    println("---- DECOMP " + f.getName() + " ----");
                    println(res.getDecompiledFunction().getC());
                }
            }
        }
        di.dispose();
    }
}
