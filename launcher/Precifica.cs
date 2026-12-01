using System;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Threading;

class Precifica
{
    static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, ".venv", "Scripts", "python.exe");
        string entry = Path.Combine(root, "iniciar.py");
        if (!File.Exists(python) || !File.Exists(entry))
        {
            Console.WriteLine("Mantenha Precifica.exe na pasta do projeto, junto de iniciar.py e .venv.");
            Console.WriteLine("Este iniciador usa o Python e os modelos instalados nesta pasta.");
            if (Array.IndexOf(args, "--check") < 0) Console.ReadLine();
            return 1;
        }
        if (Array.IndexOf(args, "--check") >= 0)
        {
            Console.WriteLine("Iniciador validado: Python e projeto encontrados.");
            return 0;
        }
        const int port = 8001;
        Console.Title = "Precifica - acesso pelo celular";
        Console.WriteLine("PRECIFICA | Teste no computador e celular\n");
        Console.WriteLine("Conecte o celular ao mesmo Wi-Fi deste computador.");
        foreach (NetworkInterface adapter in NetworkInterface.GetAllNetworkInterfaces())
        {
            if (adapter.OperationalStatus != OperationalStatus.Up || adapter.NetworkInterfaceType == NetworkInterfaceType.Loopback) continue;
            IPInterfaceProperties properties = adapter.GetIPProperties();
            if (properties.GatewayAddresses.Count == 0) continue;
            foreach (UnicastIPAddressInformation address in properties.UnicastAddresses)
                if (address.Address.AddressFamily == AddressFamily.InterNetwork)
                    Console.WriteLine("No navegador do celular: http://" + address.Address + ":" + port + "/app.html");
        }
        Console.WriteLine("No computador: http://127.0.0.1:" + port + "/app.html");
        Console.WriteLine("O computador precisa permanecer ligado com esta janela aberta.");
        Console.WriteLine("Se o Windows pedir acesso de rede, permita apenas em redes privadas de confiança.");
        Console.WriteLine("O acesso à ferramenta fica disponível aos dispositivos dessa rede, sem login.");
        Console.WriteLine("Os anúncios vêm somente do catálogo sintético. A IA continua neste computador.\n");
        try
        {
            TcpListener probe = new TcpListener(IPAddress.Any, port);
            try { probe.Start(); }
            catch (SocketException)
            {
                Console.WriteLine("A porta 8001 já está em uso. Feche o outro Precifica antes de iniciar novamente.");
                Console.ReadLine();
                return 1;
            }
            finally { probe.Stop(); }
            ProcessStartInfo info = new ProcessStartInfo(python, "-u \"" + entry + "\" --rede --port " + port);
            info.WorkingDirectory = root;
            info.UseShellExecute = false;
            info.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (Process server = Process.Start(info))
            {
                ThreadPool.QueueUserWorkItem(delegate {
                    for (int attempt = 0; attempt < 30; attempt++)
                    {
                        Thread.Sleep(1000);
                        try
                        {
                            HttpWebRequest request = (HttpWebRequest)WebRequest.Create("http://127.0.0.1:" + port + "/status");
                            request.Timeout = 1000;
                            request.Proxy = null;
                            using (WebResponse response = request.GetResponse()) { }
                            Process.Start(new ProcessStartInfo("http://127.0.0.1:" + port + "/app.html") { UseShellExecute = true });
                            return;
                        }
                        catch (Exception) { }
                    }
                });
                server.WaitForExit();
                if (server.ExitCode == 0) return 0;
                Console.WriteLine("O servidor não iniciou ou foi interrompido. Confira a mensagem acima.");
                Console.ReadLine();
                return server.ExitCode;
            }
        }
        catch (Exception exception)
        {
            Console.WriteLine("Não foi possível iniciar: " + exception.Message);
            Console.ReadLine();
            return 1;
        }
    }
}
