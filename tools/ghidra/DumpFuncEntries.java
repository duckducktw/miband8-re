import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.*;
import java.io.*;

public class DumpFuncEntries extends GhidraScript {
    public void run() throws Exception {
        String out = getScriptArgs().length > 0 ? getScriptArgs()[0] : "/tmp/funcs.txt";
        PrintWriter pw = new PrintWriter(new BufferedWriter(new FileWriter(out)));
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        int n = 0;
        while (it.hasNext()) {
            Function f = it.next();
            pw.println(String.format("0x%x %s %d", f.getEntryPoint().getOffset(), f.getName(), f.getBody().getNumAddresses()));
            n++;
        }
        pw.close();
        println("wrote " + n + " functions to " + out);
    }
}
